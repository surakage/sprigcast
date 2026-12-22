// SprigCast Companion: the streamer's phone app for SprigCast. Pair once on the home Wi-Fi, then Live (stream,
// record, blooms), Chat, Camera and Screen. No accounts and no outside servers: it only talks to your own PC.
import 'package:flutter/foundation.dart' show defaultTargetPlatform, TargetPlatform;
import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:material_ui/material_ui.dart';

import 'api/client.dart';
import 'api/model.dart';
import 'api/near.dart';
import 'api/pairing.dart';
import 'golive/live_screens.dart';
import 'golive/net_check.dart' show connectionKind;
import 'golive/phone_live.dart';
import 'log.dart';
import 'ui/form.dart';
import 'ui/guest_screen.dart';
import 'ui/home.dart';
import 'ui/pair_screen.dart';
import 'ui/splash.dart';
import 'ui/theme.dart';
import 'update_check.dart';
import 'whats_new.dart' show buildLabel, readAppVersion;
import 'i18n.dart';

void main() {
  WidgetsFlutterBinding.ensureInitialized();
  PaintingBinding.instance.imageCache.maximumSizeBytes = pictureCacheBytes;
  // Phones: upright everywhere; only the Deck tab turns the app sideways (user 2026-12-10). Tablets and open
  // foldables turn every way (user 2026-12-15: the layout follows the form factor).
  restOrientation();
  PhoneLog.start().then((_) => PhoneLog.add('app: started, $buildLabel, ${defaultTargetPlatform.name}'));
  // the saved language pick (or the phone's own language) before the first frame, so nothing flips to English first
  loadLanguage().whenComplete(() => runApp(CompanionApp()));
}

/// Dark, Light, or follow the phone ("system"). The two looks are the main app's Night Canopy and its Light twin.
final look = ValueNotifier<String>('system');

class CompanionApp extends StatefulWidget {
  const CompanionApp({super.key, this.store});
  final PairingStore? store;

  @override
  State<CompanionApp> createState() => _CompanionAppState();
}

class _CompanionAppState extends State<CompanionApp> with WidgetsBindingObserver {
  late final PairingStore store = widget.store ?? SecurePairingStore();

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addObserver(this);
    look.addListener(_changed);
    appLang.addListener(_language);
    store.look().then((saved) => look.value = saved ?? 'system');
  }

  @override
  void dispose() {
    WidgetsBinding.instance.removeObserver(this);
    look.removeListener(_changed);
    appLang.removeListener(_language);
    super.dispose();
  }

  /// A new language: every screen builds again with its words (pages keep their place and anything live keeps
  /// running; only the words change).
  void _language() {
    PhoneLog.add('app: language ${appLang.value}');
    tellNativeLanguage();
    setState(() {});
    void mark(Element e) {
      e.markNeedsBuild();
      e.visitChildren(mark);
    }

    WidgetsBinding.instance.rootElement?.visitChildren(mark);
  }

  @override
  void didChangeLocales(List<Locale>? locales) {
    // "Phone's Language": follow a change made in the phone's settings while the app is open
    if (langPick == 'system') applyLanguage();
  }

  void _changed() {
    store.keepLook(look.value);
    setState(() {});
  }

  @override
  void didChangeAppLifecycleState(AppLifecycleState state) {
    PhoneLog.add('app: ${state.name}');
    // inactive is only a moment (the notification shade, a call banner); hidden/paused is really out of sight
    if (state != AppLifecycleState.inactive) PhoneLog.away.value = state != AppLifecycleState.resumed;
    // out of sight: let go of chat pictures (emotes, badges, previews) that nothing on screen holds; they load
    // again from the phone's own cache on return
    if (state == AppLifecycleState.paused || state == AppLifecycleState.hidden) lighterAway();
    // iPhone/iPad back in front: a Screen stream that ran on while the app was away gets its live page (and End)
    if (state == AppLifecycleState.resumed && defaultTargetPlatform == TargetPlatform.iOS) {
      resumeScreenLive(appNavigator.currentState);
    }
  }

  @override
  void didChangePlatformBrightness() {
    if (look.value == 'system') setState(() {});
  }

  @override
  Widget build(BuildContext context) {
    final phoneDark = WidgetsBinding.instance.platformDispatcher.platformBrightness == Brightness.dark;
    Canopy.use(look.value == 'system' ? phoneDark : look.value == 'dark');
    return MaterialApp(
      title: 'SprigCast Companion',
      builder: (context, child) => FormWatcher(child: fitTextToScreen(context, child)),
      debugShowCheckedModeBanner: false,
      locale: Locale(appLang.value),
      supportedLocales: [for (final code in appLanguages.keys) Locale(code)],
      localizationsDelegates: GlobalMaterialLocalizations.delegates,
      theme: Canopy.theme(),
      navigatorKey: appNavigator,
      home: Splash(child: Root(store: store)),
    );
  }
}

/// The app's navigator, so start-up work (an iPhone Screen stream still running) can open a page.
final appNavigator = GlobalKey<NavigatorState>();

/// Where the phone keeps its pairing: the PC's address and the phone's own key (Keystore / Keychain).
abstract class PairingStore {
  Future<Pairing?> load();
  Future<void> save(Pairing pairing);
  Future<void> forget();
  Future<String?> look();
  Future<void> keepLook(String value);
}

class SecurePairingStore implements PairingStore {
  final _s = FlutterSecureStorage();

  @override
  Future<Pairing?> load() async {
    final host = await _s.read(key: 'host');
    final key = await _s.read(key: 'key');
    if (host == null || key == null) return null;
    return Pairing(
      host: host,
      port: int.tryParse(await _s.read(key: 'port') ?? '') ?? defaultPort,
      key: key,
      pcId: await _s.read(key: 'pcId') ?? '',
    );
  }

  @override
  Future<void> save(Pairing p) async {
    await _s.write(key: 'host', value: p.host);
    await _s.write(key: 'port', value: '${p.port}');
    await _s.write(key: 'key', value: p.key);
    await _s.write(key: 'pcId', value: p.pcId);
  }

  @override
  Future<void> forget() async {
    for (final k in ['host', 'port', 'key', 'pcId']) {
      await _s.delete(key: k);
    }
  }

  @override
  Future<String?> look() => _s.read(key: 'look');

  @override
  Future<void> keepLook(String value) => _s.write(key: 'look', value: value);
}

class Root extends StatefulWidget {
  const Root({super.key, required this.store});
  final PairingStore store;

  @override
  State<Root> createState() => _RootState();
}

class _RootState extends State<Root> {
  CompanionModel? model;
  bool loading = true;
  String? problem;

  @override
  void initState() {
    super.initState();
    // once each time the app opens (at most once a day): a newer copy in Google Play / the App Store gets a pop-up
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (mounted) checkForUpdate(context);
    });
    PaneSplit.load(); // where the line between a page and Chat was dragged to
    // iPhone/iPad: iOS may have closed the app while the screen kept streaming; show that stream again
    if (defaultTargetPlatform == TargetPlatform.iOS) {
      readAppVersion();
      WidgetsBinding.instance.addPostFrameCallback((_) => resumeScreenLive(appNavigator.currentState));
    }
    widget.store.load().then((saved) {
      if (saved != null) _start(saved.host, saved.port, key: saved.key, pcId: saved.pcId);
      setState(() => loading = false);
    });
  }

  void _start(String host, int port, {String? key, String? code, String pcId = ''}) {
    model?.dispose();
    late final CompanionModel next;
    // what's kept: the PC's address (which can move), the phone's key and the PC's id
    void keep() {
      final k = next.client.key;
      if (k == null || k.isEmpty) return;
      widget.store.save(Pairing(host: next.client.host, port: next.client.port, key: k, pcId: next.pcId));
    }

    final client =
        SprigCastClient(
            host: host,
            port: port,
            key: key,
            code: code,
            events: CompanionModel.wanted,
            onKey: (_) => keep(),
          )
          ..usbFirst =
              defaultTargetPlatform ==
              TargetPlatform
                  .android // iPhones have no adb reverse
          ..nearPc = onNetworkOf
          ..homeNetwork = () async {
            final kind = await connectionKind();
            return kind != 'mobile' && kind != 'none';
          };
    next = CompanionModel(client, pcId: pcId);
    next.onPcId = (_) => keep();
    final moved = client.onMoved;
    client.onMoved = (h, p, phone) {
      moved?.call(h, p, phone);
      keep();
    };
    next.addListener(_watch);
    model = next;
    code == null ? client.start() : client.connect();
  }

  void _watch() {
    final m = model;
    if (m == null) return;
    if (m.link == Link.unpaired || m.link == Link.codeExpired || m.link == Link.noAnswer) {
      problem = switch (m.link) {
        Link.codeExpired => t('That code was wrong or ran out. Press Pair A Device again for a new one.'),
        Link.noAnswer => noAnswerWords(m.client.why),
        _ => t('This phone was removed in SprigCast. Pair it again.'),
      };
      if (m.link == Link.unpaired) widget.store.forget();
      m.removeListener(_watch);
      m.dispose();
      setState(() => model = null);
    }
  }

  @override
  Widget build(BuildContext context) {
    if (loading) return Scaffold();
    final m = model;
    if (m == null) {
      return PairScreen(
        problem: problem,
        onGuest: () => Navigator.of(context).push(MaterialPageRoute(builder: (_) => const GuestScreen())),
        onGoLive: GoSetup.supported
            ? () => Navigator.of(context).push(MaterialPageRoute(builder: (_) => const GoLivePage()))
            : null,
        onPair: (host, port, code) => setState(() {
          problem = null;
          _start(host, port, code: code);
        }),
      );
    }
    return Home(
      model: m,
      onForget: () async {
        await widget.store.forget();
        m.removeListener(_watch);
        m.dispose();
        setState(() => model = null);
      },
    );
  }
}

/// Linking got no answer: what was found, and what to do about it.
String noAnswerWords(Why why) => switch (why) {
  Why.offWifi => t("This phone isn't on Wi-Fi. Join the same Wi-Fi as your PC, then scan the code again."),
  Why.blocked => t(
    "Your iPhone keeps this app off your home network. In Settings, open this app and turn on Local Network, then scan the code again.",
  ),
  Why.elsewhere => t(
    'This phone looks to be on a different network than your PC. Join the same Wi-Fi (not a guest network), then scan the code again.',
  ),
  Why.refused => t(
    "Your PC is there, but SprigCast isn't answering. Open Tools → Phone Companion again and scan the new code.",
  ),
  _ => t(
    "Your PC didn't answer. Pause any VPN on the phone and the PC, and look in Tools → Phone Companion: it says if Windows keeps phones out.",
  ),
};

/// Fewer decoded pictures kept in memory: chat emotes and badges are small, 40 MB holds hundreds.
const pictureCacheBytes = 40 << 20;

/// Out of sight: drops decoded pictures nothing holds (the ones on screen stay).
void lighterAway() {
  final cache = PaintingBinding.instance.imageCache;
  final before = cache.currentSizeBytes;
  cache.clear();
  if (before > 0) PhoneLog.add('app: out of sight, let go of ${before >> 10} KB of pictures');
}
