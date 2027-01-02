// SprigCast Companion: the streamer's phone app for SprigCast. Pair once on the home Wi-Fi, then Live (stream,
// record, blooms), Chat, Camera and Screen. No accounts and no outside servers: it only talks to your own PC.
import 'dart:async' show Timer, scheduleMicrotask;

import 'package:flutter/foundation.dart' show defaultTargetPlatform, TargetPlatform;
import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:material_ui/material_ui.dart';

import 'api/client.dart';
import 'api/model.dart';
import 'api/near.dart';
import 'api/pairing.dart';
import 'feel.dart';
import 'golive/live_screens.dart';
import 'golive/net_check.dart' show connectionKind;
import 'golive/phone_live.dart';
import 'live_card.dart';
import 'log.dart';
import 'ui/alerts_page.dart' show openAlert;
import 'ui/form.dart';
import 'ui/guest_screen.dart';
import 'ui/home.dart';
import 'ui/me_tab.dart' show openCrittersSide, pairAnotherPc, pairPc;
import 'ui/get_ready.dart';
import 'ui/pair_screen.dart';
import 'ui/panes.dart' show PaneSplit;
import 'ui/splash.dart';
import 'ui/theme.dart';
import 'ui/viewer_home.dart';
import 'ui/viewer_start.dart';
import 'viewer/guide.dart' show critterGuide;
import 'viewer/viewer.dart';
import 'phone_alerts.dart';
import 'phone_unlocked.dart';
import 'update_check.dart';
import 'whats_new.dart' show buildLabel, readAppVersion;
import 'i18n.dart';
import 'account/account.dart' show startAccount;
import 'account/account_pages.dart' show showDeletedNotice;

Future<void> main() async {
  WidgetsFlutterBinding.ensureInitialized();
  PaintingBinding.instance.imageCache.maximumSizeBytes = pictureCacheBytes;
  // Phones: upright everywhere; only the Deck tab turns the app sideways (user 2026-12-10). Tablets and open
  // foldables turn every way (user 2026-12-15: the layout follows the form factor).
  restOrientation();
  // the installed version first (an iPhone reads it from the system), so the log's first line names the right one
  Future.wait([PhoneLog.start(), readAppVersion()])
      .then((_) => PhoneLog.add('app: started, $buildLabel, ${defaultTargetPlatform.name}'));
  await phoneUnlocked();
  // before the first frame: the saved language, look and feel, so nothing flips after it, and the opening logos'
  // pictures. The look and pictures get a second at most.
  final saved = SecurePairingStore().look().then((v) => look.value = v ?? 'system', onError: (_) => 'system');
  final opening = Future.wait([saved, Splash.ready()])
      .timeout(const Duration(seconds: 1))
      .then((_) {}, onError: (_) {});
  Future.wait([loadLanguage(), feel.load(), loadDevice(), opening]).whenComplete(() {
    startAccount(); // (after loadDevice: an iPad says so to the account's device list)
    liveCard.look(); // from the start: this phone may go live with no PC paired
    runApp(CompanionApp());
  });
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
    feel.addListener(_felt);
    appLang.addListener(_language);
    store.look().then((saved) => look.value = saved ?? 'system');
  }

  @override
  void dispose() {
    WidgetsBinding.instance.removeObserver(this);
    look.removeListener(_changed);
    feel.removeListener(_felt);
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

  /// Text size, motion or dimming changed in Me > Look.
  void _felt() => setState(() {});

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
      builder: (context, child) {
        final media = MediaQuery.of(context);
        return FormWatcher(
          child: MediaQuery(
            data: media.copyWith(
              disableAnimations: feel.calm || media.disableAnimations,
              textScaler: feel.textSize == null ? null : TextScaler.linear(feel.textSize!),
            ),
            child: WithDuoFold(
              child: ValueListenableBuilder(
                valueListenable: KeepAwake.dims,
                builder: (context, live, _) => DimWhenIdle(
                  live: live,
                  // from in here, so the picked text size and Calmer Motion count on iPhone too
                  child: Splash(child: Builder(builder: (context) => fitTextToScreen(context, child))),
                ),
              ),
            ),
          ),
        );
      },
      debugShowCheckedModeBanner: false,
      locale: Locale(appLang.value),
      supportedLocales: [for (final code in appLanguages.keys) Locale(code)],
      localizationsDelegates: GlobalMaterialLocalizations.delegates,
      theme: feel.calm
          ? Canopy.theme().copyWith(pageTransitionsTheme: const PageTransitionsTheme(builders: _still))
          : Canopy.theme(),
      navigatorKey: appNavigator,
      home: Root(store: store),
    );
  }
}

/// Calmer Motion: pages just change.
const _still = {TargetPlatform.android: _NoMotion(), TargetPlatform.iOS: _NoMotion()};

class _NoMotion extends PageTransitionsBuilder {
  const _NoMotion();

  @override
  Widget buildTransitions<T>(
    PageRoute<T> route,
    BuildContext context,
    Animation<double> animation,
    Animation<double> secondaryAnimation,
    Widget child,
  ) => child;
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
    final [host, key, port, pcId] = await Future.wait([
      for (final k in const ['host', 'key', 'port', 'pcId']) _s.read(key: k),
    ]);
    if (host == null || key == null) return null;
    return Pairing(host: host, port: int.tryParse(port ?? '') ?? defaultPort, key: key, pcId: pcId ?? '');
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

  /// Set up to stream by itself, with no PC: the app opens on its own Go Live page, not on the first question again.
  bool phoneOnly = false;

  /// I Stream was tapped on the first screen: its own first page comes next.
  bool _streams = false;

  /// The PC linked before Pair Another PC: kept until the new one answers.
  Pairing? _before;

  @override
  void initState() {
    super.initState();
    phoneLive.addListener(_phoneLive);
    _phoneLive();
    // the PC's alerts with the app closed: a press on one (also the one that opened the app) comes here
    phoneAlerts.onAnswer = (said) {
      final top = appNavigator.currentContext;
      if (top != null) ScaffoldMessenger.of(top).showSnackBar(SnackBar(content: Text(said)));
    };
    phoneAlerts.onOpen = (m, kind) {
      final top = appNavigator.currentContext;
      if (top != null && model == m) openAlert(top, m, kind);
    };
    phoneAlerts.start();
    // once each time the app opens, behind the opening logos: a newer copy in Google Play / the App Store is their
    // third page, or a pop-up when they're gone
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (mounted) checkForUpdate(context, onOpening: Splash.update);
    });
    pairAnotherPc = _another;
    openCrittersSide = _toCritters;
    pairPc = _pairFirst;
    viewer.addListener(_side);
    PaneSplit.load(); // where the line between a page and Chat was dragged to
    // iPhone/iPad: iOS may have closed the app while the screen kept streaming; show that stream again
    if (defaultTargetPlatform == TargetPlatform.iOS) {
      readAppVersion();
      WidgetsBinding.instance.addPostFrameCallback((_) => resumeScreenLive(appNavigator.currentState));
    }
    // a phone whose secure storage can't be read (a restored backup) starts at the first page, never on an empty one
    final saved = widget.store.load().catchError((Object e) {
      PhoneLog.add('app: saved PC not read: ${e.runtimeType}');
      return null;
    });
    Future.wait([saved, viewer.load(), if (GoSetup.supported) goSetup.load().catchError((_) {})]).then((r) {
      final saved = r.first as Pairing?;
      phoneOnly = GoSetup.supported && goSetup.mode == 'phone' && goSetup.picked.isNotEmpty;
      if (saved != null) _start(saved.host, saved.port, key: saved.key, pcId: saved.pcId);
      setState(() => loading = false);
      // "Your Account Was Deleted", once, at the first open after it
      WidgetsBinding.instance.addPostFrameCallback((_) {
        final c = appNavigator.currentContext;
        if (c != null && c.mounted) showDeletedNotice(c);
      });
    });
  }

  @override
  void dispose() {
    phoneLive.removeListener(_phoneLive);
    if (pairAnotherPc == _another) pairAnotherPc = null;
    if (pairPc == _pairFirst) pairPc = null;
    if (openCrittersSide == _toCritters) openCrittersSide = null;
    viewer.removeListener(_side);
    super.dispose();
  }

  bool _watching = false;

  void _side() {
    if (_watching == viewer.watching && !viewer.watching) return;
    _watching = viewer.watching;
    if (mounted) setState(() {});
  }

  /// Over to the viewer's side, from Me or the first screen.
  void _toCritters() {
    if (phoneLive.live || phoneLive.starting) return; // its Stop and Mute stay within reach
    critterGuide.load();
    appNavigator.currentState?.popUntil((r) => r.isFirst);
    viewer.setWatching(true);
  }

  void _phoneLive() {
    if (phoneLive.live) Splash.aside.value = true;
  }

  /// Pair Another PC: the same scan page over everything. The PC linked now stays linked if the new one doesn't work.
  /// No PC paired, on the Stream tab or Me: My PC > Pair A PC opens the pairing screen (Petal's layout 1).
  void _pairFirst(BuildContext context) {
    Navigator.of(context).popUntil((r) => r.isFirst);
    setState(() {
      phoneOnly = false;
      _streams = true;
    });
  }

  void _another(BuildContext context) {
    final nav = Navigator.of(context, rootNavigator: true);
    nav.push(
      MaterialPageRoute<void>(
        builder: (_) => PairScreen(
          onPair: (host, port, code) async {
            _before = await widget.store.load();
            nav.popUntil((r) => r.isFirst);
            if (!mounted) return;
            _start(host, port, code: code);
            setState(() {});
          },
        ),
      ),
    );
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
    phoneAlerts.attach(next); // before the model reads its Control From Anywhere secret back
    next.onPcId = (_) => keep();
    final moved = client.onMoved;
    client.onMoved = (h, p, phone) {
      moved?.call(h, p, phone);
      keep();
    };
    next.addListener(_watch);
    model = next;
    if (code != null) goSetup.setMode('pc'); // just linked: the PC runs the stream (Change says otherwise)
    _getReady = code != null;
    code == null ? client.start() : client.connect();
  }

  /// Just paired: Get Ready opens once the PC has said what it can do.
  bool _getReady = false;

  void _watch() {
    final m = model;
    if (m == null) return;
    if (m.link == Link.connected) _before = null;
    if (_getReady && m.link == Link.connected && m.features.isNotEmpty) {
      _getReady = false;
      // a moment for the PC's Control From Anywhere answer, which comes after app.info
      Timer(const Duration(seconds: 2), () {
        final top = appNavigator.currentState;
        if (!mounted || model != m || m.link != Link.connected || top == null || !getReadyHelps(m)) return;
        PhoneLog.add('link: Get Ready shown after pairing');
        top.push(MaterialPageRoute<void>(builder: (_) => GetReadyPage(model: m)));
      });
    }
    if (m.link == Link.unpaired || m.link == Link.codeExpired || m.link == Link.noAnswer) {
      problem = switch (m.link) {
        Link.codeExpired => t('That code was wrong or ran out. Press Pair A Device again for a new one.'),
        Link.noAnswer => noAnswerWords(m.client.why),
        _ => t('This phone was removed in SprigCast. Pair it again.'),
      };
      final before = _before;
      _before = null;
      if (before != null && m.link != Link.unpaired) {
        // the new PC didn't take it: back to the one that worked
        m.removeListener(_watch);
        final said = problem!;
        problem = null;
        model = null;
        scheduleMicrotask(m.dispose); // it is still telling its listeners: never under them
        _start(before.host, before.port, key: before.key, pcId: before.pcId);
        setState(() {});
        final top = appNavigator.currentContext;
        if (top != null) {
          ScaffoldMessenger.of(top).showSnackBar(SnackBar(content: Text(said), duration: const Duration(seconds: 6)));
        }
        return;
      }
      if (m.link == Link.unpaired) widget.store.forget();
      m.removeListener(_watch);
      scheduleMicrotask(m.dispose); // it is still telling its listeners: never under them
      setState(() => model = null);
    }
  }

  @override
  Widget build(BuildContext context) {
    if (loading) return Scaffold();
    final m = model;
    if (viewer.watching) {
      void stream() {
        _streams = true;
        viewer.setWatching(false);
      }

      return viewer.signedIn
          ? ViewerHome(viewer: viewer, linked: m != null || phoneOnly, onStream: stream)
          : ViewerSignIn(
              viewer: viewer,
              onBack: () {
                _streams = false;
                viewer.setWatching(false);
              },
            );
    }
    if (m == null && !phoneOnly && problem == null && !_streams) {
      return WelcomePage(onStream: () => setState(() => _streams = true), onWatch: _toCritters);
    }
    if (m == null) {
      if (phoneOnly && problem == null) return const GoLivePage();
      return PairScreen(
        problem: problem,
        onBack: () => setState(() {
          _streams = false;
          problem = null;
        }),
        onGuest: () => Navigator.of(context).push(MaterialPageRoute(builder: (_) => const GuestScreen())),
        onGoLive: GoSetup.supported
            ? () {
                goSetup.setMode('phone');
                setState(() {
                  phoneOnly = true;
                  problem = null;
                });
              }
            : null,
        onPair: (host, port, code) => setState(() {
          problem = null;
          _start(host, port, code: code);
        }),
      );
    }
    return Home(
      key: ObjectKey(m), // another PC starts Home fresh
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
    "Your PC is there, but SprigCast isn't answering. Open Tools > Phone & Guests again and scan the new code.",
  ),
  _ => t(
    "Your PC didn't answer. Pause any VPN on the phone and the PC, and look in Tools > Phone & Guests: it says if Windows keeps phones out.",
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
