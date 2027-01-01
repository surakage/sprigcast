// Me (Petal phone v2, user 2026-12-22): the menu as a tab. My PC on top, then Streaming (Places, My Cards, Picture,
// Join A Friend's Stream) and This App (Look, Updates, Help And Logs, Tip). Each row opens its own page.
//
// A phone with no PC linked gets the same page without the PC rows (user 2026-12-19: phone-only streamers were
// locked out of Updates and Send Logs).
import 'dart:async';

import 'package:material_ui/material_ui.dart';
import 'package:url_launcher/url_launcher.dart';

import '../api/client.dart' show Link, Why;
import '../account/account_pages.dart' show AccountIntroPage, AccountPage, AccountRow;
import '../api/model.dart';
import '../feel.dart';
import '../golive/cards_page.dart';
import '../golive/handoff_sheet.dart' show canHandOff, showHandoff;
import '../golive/phone_live.dart';
import '../golive/picture.dart';
import '../golive/places_page.dart';
import '../golive/setup.dart' show ReadAloudSwitch;
import '../i18n.dart';
import '../log.dart';
import '../main.dart' show look;
import 'bot_tab.dart';
import 'camera_tab.dart' show awayWords;
import 'critters_page.dart';
import 'form.dart' show onDevice, tabletScreen, thisDeviceOnly;
import 'guest_screen.dart';
import 'help_page.dart';
import 'get_ready.dart' show AnywhereState, canAskAnywhere;
import 'kit.dart';
import 'panes.dart';
import 'alerts_page.dart';
import 'anywhere_ui.dart';
import 'theme.dart';
import 'tour.dart' show tourKeys;
import 'tip.dart';
import 'updates_page.dart';

/// Pair another PC while one is linked (set by the app's Root; null in tests and where there's nothing to pair).
void Function(BuildContext context)? pairAnotherPc;

/// Over to the viewer's side, My Critters (set by the app's Root; null in tests).
VoidCallback? openCrittersSide;

/// Forget this PC, set by Home so the Go Live pages can do it too.
VoidCallback? goForget;

/// Me as a page of its own: from the pairing screen and the Go Live pages.
Future<void> openMe(BuildContext context, CompanionModel? model) => openPage(
  context,
  KitPage(
    title: t('Me'),
    child: MeTab(model: model),
  ),
);

/// The words and colour for how the PC link is now.
(String, Color) linkWords(CompanionModel? m) => switch (m?.link ?? Link.unpaired) {
  Link.connected when m!.viaAnywhere => (t('Connected From Anywhere'), Canopy.details),
  Link.connected => (t('Connected'), Canopy.accent),
  _ when m != null && m.pcOffline => (t('Your PC Is Offline'), Canopy.standBy),
  _ when m != null && m.anywhereSwitchedOff && m.awayFromPc => (t('Control From Anywhere Is Off'), Canopy.muted),
  Link.connecting => (t('Connecting…'), Canopy.warn),
  Link.reconnecting when m!.pcClosed => (t("SprigCast Isn't Open"), Canopy.warn),
  Link.reconnecting when m!.client.why == Why.blocked => (t('Not Connected'), Canopy.warn),
  Link.reconnecting => (t('Trying Again…'), Canopy.warn),
  // with Control From Anywhere on, off Wi-Fi is only a moment before the link goes through the room (user 2027-01-01:
  // "it says pc link needs wifi when first open and then a few seconds it switches to anywhere")
  Link.needsWifi when m != null && m.anywhereOn => (t('Connecting…'), Canopy.warn),
  Link.needsWifi => (t('Needs Wi-Fi'), Canopy.warn),
  _ => (t('No PC Paired'), Canopy.muted),
};

class MeTab extends StatefulWidget {
  const MeTab({super.key, this.model, this.guided = false});
  final CompanionModel? model;

  /// Pip's tour points at this one (the tab; it also opens as a page over others).
  final bool guided;

  @override
  State<MeTab> createState() => _MeTabState();
}

class _MeTabState extends State<MeTab> {
  @override
  Widget build(BuildContext context) {
    final m = widget.model;
    return ListenableBuilder(
      listenable: Listenable.merge([?m, ?m?.critters, goSetup, look, phoneLive]),
      builder: (context, _) {
        final (words, color) = linkWords(m);
        final phone = GoSetup.supported;
        final tile = small(context) ? 30.0 : 36.0;
        return EvenPage(
          // every row in sight on a small phone
          rows: small(context)
              ? 40
              : MediaQuery.sizeOf(context).height >= upright
              ? roomyRows(context)
              : null,
          children: [
            ListCard(
              key: widget.guided ? tourKeys['mypc'] : null,
              children: [
                AccountRow(picked: OtherSide.shows(context, AccountPage) || OtherSide.shows(context, AccountIntroPage)),
                KitRow(
                  key: const Key('meMyPc'),
                  picked: OtherSide.shows(context, MyPcPage),
                  leading: KitTile(Icons.desktop_windows_rounded, Canopy.details, size: small(context) ? 42 : 48),
                  title: t('My PC'),
                  sub: words,
                  subColor: color,
                  big: true,
                  onTap: () => m == null ? showStreamFrom(context, null) : openPage(context, MyPcPage(model: m)),
                ),
              ],
            ),
            Group(
              key: widget.guided ? tourKeys['streaming'] : null,
              label: t('Streaming'),
              child: ListCard(
                children: [
                  if (phone || m != null)
                    KitRow(
                      key: const Key('mePlaces'),
                      picked: OtherSide.shows(context, PlacesPage),
                      leading: KitTile(Icons.sensors_rounded, Canopy.add, size: tile),
                      title: t('Places'),
                      sub: placesWords(m),
                      onTap: () => openPage(context, PlacesPage(model: m)),
                    ),
                  // the phone's own picture and cards, one row (Petal's review 4)
                  if (phone)
                    KitRow(
                      key: const Key('meThisStream'),
                      picked: OtherSide.shows(context, PhoneStreamPage),
                      leading: KitTile(Icons.smartphone_rounded, Canopy.standBy, size: tile),
                      title: onDevice(
                        t("This Phone's Stream"),
                        ipad: t("This iPad's Stream"),
                        tablet: t("This Tablet's Stream"),
                      ),
                      sub: t('Picture and cards'),
                      onTap: () => openPage(context, const PhoneStreamPage()),
                    ),
                  // small phones have it one tap away in Chat's header, which leaves room here for every row
                  if (m?.chatBot != null)
                    KitRow(
                      key: const Key('meBot'),
                      leading: KitTile(Icons.smart_toy_rounded, Canopy.logs, size: tile),
                      title: t('Chat Bot'),
                      onTap: () => openBot(context, m!),
                    ),
                  if (m != null && m.critters.here)
                    KitRow(
                      key: const Key('meCritters'),
                      picked: OtherSide.shows(context, CrittersPage),
                      leading: KitTile(Icons.pets_rounded, Canopy.save.edge, size: tile),
                      title: 'Critter Catch',
                      onTap: () => openCritters(context, m),
                    ),
                  KitRow(
                    key: const Key('meFriend'),
                    leading: KitTile(Icons.group_add_rounded, Canopy.camera, size: tile),
                    title: t("Join A Friend's Stream"),
                    // the whole screen, also on an open fold: a friend's stream has its own camera view
                    onTap: () => Navigator.of(
                      context,
                      rootNavigator: true,
                    ).push(MaterialPageRoute<void>(builder: (_) => const GuestScreen())),
                  ),
                ],
              ),
            ),
            ListCard(
              children: [
                KitRow(
                  key: const Key('meApp'),
                  picked: OtherSide.shows(context, AppSettingsPage),
                  leading: KitTile(Icons.settings_rounded, Canopy.standBy, size: tile),
                  title: t('App Settings'),
                  sub: t('Look, updates and help'),
                  onTap: () => openPage(context, AppSettingsPage(model: m)),
                ),
              ],
            ),
          ],
        );
      },
    );
  }
}

/// Me > This Phone's Stream: the picture it sends and its cards (Petal's review 4).
class PhoneStreamPage extends StatelessWidget {
  const PhoneStreamPage({super.key});

  @override
  Widget build(BuildContext context) => KitPage(
    title: onDevice(t("This Phone's Stream"), ipad: t("This iPad's Stream"), tablet: t("This Tablet's Stream")),
    child: ListenableBuilder(
      listenable: goSetup,
      builder: (context, _) {
        final tile = small(context) ? 30.0 : 36.0;
        return EvenPage(
          spread: MainAxisAlignment.start, // the list starts under the title, as drawn (Petal)
          children: [
            ListCard(
              children: [
                KitRow(
                  key: const Key('mePicture'),
                  leading: KitTile(Icons.high_quality_rounded, Canopy.menu, size: tile),
                  title: t('Picture'),
                  sub: pictureWords(goSetup.quality),
                  onTap: () => showPictureSheet(context),
                ),
                KitRow(
                  key: const Key('meCards'),
                  picked: OtherSide.shows(context, CardsPage),
                  leading: KitTile(Icons.image_rounded, Canopy.standBy, size: tile),
                  title: t('My Cards'),
                  sub: t('Stand By, Privacy and more'),
                  onTap: () => openPage(context, const CardsPage()),
                ),
              ],
            ),
          ],
        );
      },
    ),
  );
}

/// Me > App Settings: the app's own rows, and your critters as a viewer (Petal's review 4).
class AppSettingsPage extends StatefulWidget {
  const AppSettingsPage({super.key, this.model});
  final CompanionModel? model;

  @override
  State<AppSettingsPage> createState() => _AppSettingsPageState();
}

class _AppSettingsPageState extends State<AppSettingsPage> {
  bool _tip = false;

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    tipAllowed(Theme.of(context).platform).then((yes) {
      if (mounted && yes != _tip) setState(() => _tip = yes);
    });
  }

  @override
  Widget build(BuildContext context) => KitPage(
    title: t('App Settings'),
    child: ListenableBuilder(
      listenable: Listenable.merge([look, phoneLive]),
      builder: (context, _) {
        final m = widget.model;
        final tile = small(context) ? 30.0 : 36.0;
        return EvenPage(
          spread: MainAxisAlignment.start, // the list starts under the title, as drawn (Petal)
          children: [
            ListCard(
              children: [
                KitRow(
                  key: const Key('meLook'),
                  picked: OtherSide.shows(context, LookPage),
                  leading: KitTile(Icons.palette_rounded, Canopy.menu, size: tile),
                  title: t('Look'),
                  sub: lookName(look.value),
                  onTap: () => openPage(context, const LookPage()),
                ),
                // (not while this phone streams by itself: its Stop and Mute would be out of reach)
                if (openCrittersSide case final go? when !phoneLive.live && !phoneLive.starting)
                  KitRow(
                    key: const Key('meWatch'),
                    leading: KitTile(Icons.pets_rounded, Canopy.add, size: tile),
                    title: t('My Critters As A Viewer'),
                    onTap: go,
                  ),
                KitRow(
                  key: const Key('meUpdates'),
                  picked: OtherSide.shows(context, UpdatesPage),
                  leading: KitTile(Icons.system_update_rounded, Canopy.apply.edge, size: tile),
                  title: t('Updates'),
                  onTap: () => openPage(context, UpdatesPage(model: m)),
                ),
                KitRow(
                  key: const Key('meHelp'),
                  picked: OtherSide.shows(context, HelpPage),
                  leading: KitTile(Icons.help_rounded, Canopy.details, size: tile),
                  title: t('Help And Logs'),
                  onTap: () => openPage(context, HelpPage(model: m)),
                ),
                if (_tip)
                  KitRow(
                    key: const Key('meTip'),
                    leading: KitTile(Icons.favorite_rounded, Canopy.tip.$1, size: tile),
                    title: t('Tip SlothBloom'),
                    onTap: () => launchUrl(tipUrl, mode: LaunchMode.externalApplication),
                  ),
              ],
            ),
          ],
        );
      },
    ),
  );
}

/// Me > My PC > From Anywhere: Control (Turn On asks the PC, which shows its own Allow) and this phone's camera.
class FromAnywherePage extends StatelessWidget {
  const FromAnywherePage({super.key, required this.model, required this.code});
  final CompanionModel model;
  final String code;

  @override
  Widget build(BuildContext context) => KitPage(
    title: t('From Anywhere'),
    child: ListenableBuilder(
      listenable: model,
      builder: (context, _) {
        final m = model, tight = small(context);
        final away = m.away[code];
        return EvenPage(
          spread: MainAxisAlignment.start,
          children: [
            Column(
              children: [
                Icon(Icons.public_rounded, size: tight ? 44 : 56, color: anywhereBlue),
                SizedBox(height: tight ? 6 : 10),
                Text(
                  t('Off your home Wi-Fi, on mobile data too.'),
                  textAlign: TextAlign.center,
                  style: TextStyle(color: Canopy.muted, fontSize: 14.5, fontWeight: FontWeight.w600),
                ),
              ],
            ),
            ListCard(
              children: [
                KitRow(
                  key: const Key('anywhereControl'),
                  leading: Icon(Icons.tune_rounded, color: Canopy.text),
                  title: t('Control'),
                  sub: t('Blooms, sound, chat and the Deck'),
                  keepSub: true,
                  trailing: AnywhereState(model: m, buttonKey: const Key('anywhereTurnOn')),
                ),
                if (m.canAway && code.isNotEmpty)
                  SwitchRow(
                    key: const Key('pcAway'),
                    leading: Icon(Icons.videocam_outlined, color: Canopy.text),
                    title: t('Camera'),
                    sub: away?.on == true
                        ? awayWords(away!.state)
                        : onDevice(
                            t("Send this phone's camera to SprigCast"),
                            ipad: t("Send this iPad's camera to SprigCast"),
                            tablet: t("Send this tablet's camera to SprigCast"),
                          ),
                    keepSub: true,
                    value: away?.on == true,
                    onChanged: m.link == Link.connected ? (v) => m.setAway(code, v).catchError((_) {}) : null,
                  ),
              ],
            ),
            if (!m.anywhereOn)
              Text(
                canAskAnywhere(m)
                    ? t('Your PC asks you to allow Control.')
                    : t('Turn it on in SprigCast: Tools > Phone & Guests'),
                textAlign: TextAlign.center,
                style: TextStyle(color: Canopy.muted, fontSize: 13.5),
              ),
          ],
        );
      },
    ),
  );
}

/// The Chat Bot's page (it used to be a tab).
Future<void> openBot(BuildContext context, CompanionModel model) => openPage(
  context,
  KitPage(
    title: t('Chat Bot'),
    child: BotTab(model: model),
  ),
);

/// Me > My PC: how the link is, the switches that need the PC, another PC, and Forget on its own in red.
class MyPcPage extends StatefulWidget {
  const MyPcPage({super.key, required this.model});
  final CompanionModel model;

  @override
  State<MyPcPage> createState() => _MyPcPageState();
}

class _MyPcPageState extends State<MyPcPage> {
  Timer? _timer;
  int? _ms;
  String _code = '';

  CompanionModel get m => widget.model;

  @override
  void initState() {
    super.initState();
    _measure();
    _timer = Timer.periodic(const Duration(seconds: 3), (_) {
      if (!PhoneLog.away.value) _measure();
    });
    m.cameraCode().then((c) {
      if (mounted) setState(() => _code = c);
    });
  }

  @override
  void dispose() {
    _timer?.cancel();
    super.dispose();
  }

  Future<void> _measure() async {
    final took = await m.ping();
    if (mounted) setState(() => _ms = took?.inMilliseconds);
  }

  @override
  Widget build(BuildContext context) => KitPage(
    title: t('My PC'),
    child: ListenableBuilder(
      listenable: Listenable.merge([m, PhoneLog.sendToPc, goSetup]),
      builder: (context, _) {
        final (words, color) = linkWords(m);
        final on = m.link == Link.connected;
        final tight = small(context);
        final ms = _ms;
        // from anywhere (mobile data, the relay) answers take longer and that's normal: its own scale (Petal)
        final (good, fair) = m.viaAnywhere ? (150, 400) : (60, 200);
        final (signal, signalColor) = ms == null
            ? ('', Canopy.muted)
            : ms <= good
            ? (t('Good|signal'), Canopy.accent)
            : ms <= fair
            ? (t('Fair|signal'), Canopy.warn)
            : (t('Slow|signal'), Canopy.bad);
        final away = m.away[_code];
        return EvenPage(
          rows: roomyRows(context),
          children: [
            Column(
              children: [
                KitTile(Icons.desktop_windows_rounded, Canopy.details, size: tight ? 68 : 88),
                SizedBox(height: tight ? 8 : 12),
                Container(
                  key: const Key('pcLink'),
                  padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 6),
                  decoration: BoxDecoration(
                    color: Canopy.card,
                    borderRadius: BorderRadius.circular(999),
                    border: Border.all(color: Canopy.sectionEdge),
                  ),
                  child: Row(
                    mainAxisSize: MainAxisSize.min,
                    children: [
                      if (m.viaAnywhere)
                        Icon(Icons.public_rounded, size: 16, color: anywhereBlue)
                      else
                        Icon(Icons.circle, size: 9, color: color),
                      const SizedBox(width: 8),
                      Flexible(
                        child: Text(
                          !on
                              ? words
                              : m.viaAnywhere
                              ? t('Connected From Anywhere')
                              : m.client.viaUsb
                              ? t('Connected Over USB')
                              : t('Connected Over Wi-Fi'),
                          style: TextStyle(fontWeight: FontWeight.w800, fontSize: 15, color: Canopy.bright),
                        ),
                      ),
                    ],
                  ),
                ),
              ],
            ),
            ListCard(
              children: [
                KitRow(
                  title: t('Signal'),
                  sub: ms == null ? t('Not Connected') : t('Answers in {0} ms', [ms]),
                  keepSub: true,
                  trailing: Text(
                    signal,
                    style: TextStyle(fontWeight: FontWeight.w800, fontSize: 14.5, color: signalColor),
                  ),
                ),
                if (GoSetup.supported)
                  KitRow(
                    key: const Key('streamFrom'),
                    title: t('Stream From'),
                    value: goSetup.mode == 'phone' ? t('This Phone Only') : t('My PC'),
                    onTap: () => showStreamFrom(context, m),
                  ),
                // one row for both: on if either is, and which in the second line (Petal's review 5)
                KitRow(
                  key: const Key('pcAnywhere'),
                  leading: Icon(Icons.public_rounded, color: anywhereBlue),
                  title: t('From Anywhere'),
                  sub: m.anywhereOn || away?.on == true
                      ? [if (m.anywhereOn) t('Control'), if (away?.on == true) t('Camera')].join(' · ')
                      : t("Control this PC when you're out"),
                  keepSub: true,
                  value: m.anywhereOn || away?.on == true ? t('On') : t('Off'),
                  onTap: () => openPage(context, FromAnywherePage(model: m, code: _code)),
                ),
                if (m.anywhereOn)
                  KitRow(
                    key: const Key('pcAlerts'),
                    leading: Icon(Icons.notifications_none_rounded, color: Canopy.text),
                    title: t('Alerts||phone'),
                    onTap: () => openPage(context, AlertsPage(model: m)),
                  ),
                SwitchRow(
                  key: const Key('pcLogs'),
                  title: t('Save Logs On My PC'),
                  sub: t('Helps fix problems'),
                  value: PhoneLog.sendToPc.value,
                  onChanged: (v) {
                    PhoneLog.sendToPc.value = v;
                    if (v) PhoneLog.unsent.addAll(PhoneLog.recent);
                    m.logs.arm();
                  },
                ),
              ],
            ),
            if (pairAnotherPc != null)
              ListCard(
                children: [
                  KitRow(
                    key: const Key('pairAnother'),
                    leading: KitTile(Icons.qr_code_scanner_rounded, Canopy.apply.edge, size: tight ? 30 : 36),
                    title: t('Pair Another PC'),
                    sub: t('Scan the code on that PC'),
                    onTap: () => pairAnotherPc!(context),
                  ),
                ],
              ),
            Center(
              child: TextButton(
                key: const Key('menuForget'),
                onPressed: _forget,
                child: Text(
                  t('Forget This PC'),
                  style: TextStyle(fontWeight: FontWeight.w800, fontSize: 16, color: Canopy.bad),
                ),
              ),
            ),
          ],
        );
      },
    ),
  );

  Future<void> _forget() async {
    final yes = await showKitSheet<bool>(
      context,
      (context) => KitSheet(
        title: t('Forget This PC?'),
        bottom: BigButton(
          key: const Key('forgetYes'),
          label: t('Forget This PC'),
          job: Canopy.remove,
          onTap: () => Navigator.pop(context, true),
        ),
        children: [
          Text(
            t('You will need its code to pair again. Your places and cards stay on this phone.'),
            style: TextStyle(color: Canopy.text, fontSize: 15.5, fontWeight: FontWeight.w600, height: 1.35),
          ),
        ],
      ),
    );
    if (yes != true || !mounted) return;
    Navigator.of(context).popUntil((r) => r.isFirst);
    goForget?.call();
  }
}

/// Stream From: the PC runs the stream (the phone is the remote), or this phone streams by itself.
Future<void> showStreamFrom(BuildContext context, CompanionModel? m) => showKitSheet<void>(
  context,
  (context) => ListenableBuilder(
    listenable: Listenable.merge([?m, goSetup, phoneLive]),
    builder: (context, _) {
      // only a live phone holds My PC: a live PC can always be taken back to (Dew's hand-off test 2027-01-01)
      final phoneBusy = phoneLive.live || phoneLive.starting;
      final busy = phoneBusy || (m?.live ?? false);
      final (words, color) = linkWords(m);
      final phone = m == null || goSetup.mode == 'phone';
      final moveHere = m != null && !phone && !phoneBusy && canHandOff(m);
      void pick(String mode) {
        Buzz.selectionClick();
        goSetup.setMode(mode);
      }

      return KitSheet(
        title: t('Stream From'),
        closeLabel: t('Done'),
        children: [
          PickCard(
            key: const Key('from-pc'),
            leading: KitTile(Icons.desktop_windows_rounded, Canopy.details, size: 44),
            title: t('My PC'),
            text: t('SprigCast on your PC runs the stream. The phone is the remote.'),
            note: words,
            noteColor: color,
            picked: !phone,
            onTap: m == null
                ? (pairAnotherPc == null ? null : () => pairAnotherPc!(context))
                : phoneBusy
                ? null
                : () => pick('pc'),
          ),
          if (GoSetup.supported)
            PickCard(
              key: const Key('from-phone'),
              leading: KitTile(
                tabletScreen() ? Icons.tablet_rounded : Icons.smartphone_rounded,
                Canopy.camera,
                size: 44,
              ),
              title: thisDeviceOnly(),
              text: t('It streams by itself with its camera or screen. No PC needed.'),
              // the PC is live: this moves its stream here (Move to This Phone) instead of being locked
              note: moveHere ? t('Your PC is live: this moves the stream here.') : null,
              noteColor: Canopy.accent,
              picked: phone,
              onTap: moveHere
                  ? () {
                      final nav = Navigator.of(context);
                      nav.pop();
                      showHandoff(nav.context, m);
                    }
                  : busy
                  ? null
                  : () => pick('phone'),
            ),
          if (m != null && pairAnotherPc != null)
            ListCard(
              children: [
                KitRow(
                  leading: KitTile(Icons.qr_code_scanner_rounded, Canopy.apply.edge, size: 34),
                  title: t('Pair Another PC'),
                  sub: t('Scan the code on that PC'),
                  onTap: () => pairAnotherPc!(context),
                ),
              ],
            ),
          if (!moveHere)
            Text(
              phoneBusy || busy && !phone
                  ? t("You're live now. End the stream to switch.")
                  : t("You can switch any time you're not live."),
              textAlign: TextAlign.center,
              style: TextStyle(color: Canopy.muted, fontSize: 14, fontWeight: FontWeight.w700),
            ),
        ],
      );
    },
  ),
);

String lookName(String id) => switch (id) {
  'dark' => t('Dark'),
  'light' => t('Light|theme'),
  _ => tabletScreen() ? t('Same As Tablet') : t('Same As Phone'),
};

/// Me > Look: the theme, text and motion, what happens while live, and the language.
class LookPage extends StatelessWidget {
  const LookPage({super.key});

  static List<(double?, String)> get sizes => [
    (null, tabletScreen() ? t('Same As Tablet') : t('Same As Phone')),
    (0.9, t('Small')),
    (1.0, t('Normal|size')),
    (1.15, t('Large')),
    (1.3, t('Largest')),
  ];

  static String _language(String pick) =>
      pick == 'system' ? (tabletScreen() ? t("Tablet's Language") : t("Phone's Language")) : appLanguages[pick] ?? pick;

  Future<void> _choose<T>(
    BuildContext context,
    String title,
    List<(T, String, String?)> all,
    T now,
    void Function(T) pick, {
    String key = 'pick',
  }) => showKitSheet<void>(
    context,
    (context) => KitSheet(
      title: title,
      children: [
        ListCard(
          children: [
            for (final (value, name, sub) in all)
              KitRow(
                key: Key('${key}_${value ?? 'system'}'),
                title: name,
                sub: sub,
                keepSub: true,
                trailing: RadioDot(on: value == now),
                onTap: () {
                  Buzz.selectionClick();
                  Navigator.pop(context);
                  pick(value);
                },
              ),
          ],
        ),
      ],
    ),
  );

  @override
  Widget build(BuildContext context) => KitPage(
    title: t('Look'),
    child: ListenableBuilder(
      listenable: Listenable.merge([look, feel, appLang]),
      builder: (context, _) {
        final tight = small(context);
        return EvenPage(
          children: [
            Group(
              label: t('Theme'),
              child: Row(
                children: [
                  for (final (i, id) in const ['system', 'dark', 'light'].indexed) ...[
                    if (i > 0) const SizedBox(width: 10),
                    Expanded(
                      child: _ThemeCard(
                        key: Key('look-$id'),
                        id: id,
                        tall: tight ? 74 : 150,
                        picked: look.value == id,
                        onTap: () {
                          Buzz.selectionClick();
                          look.value = id;
                        },
                      ),
                    ),
                  ],
                ],
              ),
            ),
            Group(
              label: t('Text And Motion'),
              child: ListCard(
                children: [
                  KitRow(
                    key: const Key('textSize'),
                    title: t('Text Size'),
                    value: sizes.firstWhere((s) => s.$1 == feel.textSize, orElse: () => sizes.first).$2,
                    onTap: () => _choose<double?>(
                      context,
                      t('Text Size'),
                      [for (final (v, n) in sizes) (v, n, null)],
                      feel.textSize,
                      (v) => feel.set(textSize: () => v),
                      key: 'text',
                    ),
                  ),
                  SwitchRow(
                    key: const Key('calmMotion'),
                    title: t('Calmer Motion'),
                    sub: t('Fewer moving parts'),
                    value: feel.calm,
                    onChanged: (v) => feel.set(calm: v),
                  ),
                  SwitchRow(
                    key: const Key('buzzTaps'),
                    title: t('Buzz On Taps'),
                    value: feel.buzz,
                    onChanged: (v) => feel.set(buzz: v),
                  ),
                ],
              ),
            ),
            Group(
              label: t('While Live'),
              child: ListCard(
                children: [
                  SwitchRow(
                    key: const Key('keepOn'),
                    title: t('Keep Screen On'),
                    value: feel.keepOn,
                    onChanged: (v) => feel.set(keepOn: v),
                  ),
                  SwitchRow(
                    key: const Key('dimLive'),
                    title: t('Dim After 1 Minute'),
                    sub: t('Saves battery, tap to wake'),
                    value: feel.dim,
                    onChanged: (v) => feel.set(dim: v),
                  ),
                  SwitchRow(
                    key: const Key('lockCard'),
                    title: t('Lock Screen Controls'),
                    sub: t('Mute, Clip and Stand By while locked'),
                    value: feel.lockCard,
                    onChanged: (v) => feel.set(lockCard: v),
                  ),
                  if (GoSetup.supported) const ReadAloudSwitch(key: Key('readAloudSwitch')),
                ],
              ),
            ),
            ListCard(
              children: [
                KitRow(
                  key: const Key('menuLanguage'),
                  title: t('Language'),
                  value: _language(langPick),
                  onTap: () => _choose<String>(
                    context,
                    t('Language'),
                    [
                      for (final p in ['system', ...appLanguages.keys])
                        (p, _language(p), p == 'system' ? appLanguages[phoneLanguage()] ?? 'English' : null),
                    ],
                    langPick,
                    pickLanguage,
                    key: 'lang',
                  ),
                ),
              ],
            ),
          ],
        );
      },
    ),
  );
}

/// A small picture of the app in that look: its real colours, half and half for Same As Phone.
class _ThemeCard extends StatelessWidget {
  const _ThemeCard({super.key, required this.id, required this.tall, required this.picked, required this.onTap});
  final String id;
  final double tall;
  final bool picked;
  final VoidCallback onTap;

  Widget _page(CanopyColors c) => ColoredBox(
    color: c.bg,
    child: LayoutBuilder(
      builder: (context, box) {
        final w = box.maxWidth;
        Widget bar(double part, double h, Color color) => Container(
          width: w * part,
          height: h,
          margin: const EdgeInsets.only(bottom: 6),
          decoration: BoxDecoration(
            color: color,
            borderRadius: BorderRadius.circular(5),
            border: Border.all(color: c.sectionEdge),
          ),
        );
        final h = tall * 0.13;
        return Padding(
          padding: EdgeInsets.symmetric(horizontal: w * 0.14),
          child: Column(
            mainAxisAlignment: MainAxisAlignment.center,
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              bar(0.72, h * 1.3, Canopy.save.fill),
              bar(0.72, h, c.section),
              if (tall > 100) bar(0.72, h, c.section),
              bar(0.45, h, c.button),
            ],
          ),
        );
      },
    ),
  );

  @override
  Widget build(BuildContext context) => Semantics(
    button: true,
    selected: picked,
    label: lookName(id),
    excludeSemantics: true,
    child: GestureDetector(
      onTap: onTap,
      child: Column(
        children: [
          Container(
            height: tall,
            clipBehavior: Clip.antiAlias,
            foregroundDecoration: BoxDecoration(
              borderRadius: BorderRadius.circular(16),
              border: Border.all(color: picked ? Canopy.pickRing : Canopy.sectionEdge, width: picked ? 3 : 1.5),
            ),
            decoration: BoxDecoration(borderRadius: BorderRadius.circular(16)),
            child: switch (id) {
              'dark' => _page(nightCanopy),
              'light' => _page(morningCanopy),
              _ => Stack(
                children: [
                  Positioned.fill(child: _page(morningCanopy)),
                  Positioned.fill(
                    child: ClipRect(clipper: const _LeftHalf(), child: _page(nightCanopy)),
                  ),
                ],
              ),
            },
          ),
          const SizedBox(height: 5),
          FittedBox(
            fit: BoxFit.scaleDown,
            child: Text(
              lookName(id),
              style: TextStyle(fontWeight: FontWeight.w800, fontSize: 14, color: picked ? Canopy.bright : Canopy.muted),
            ),
          ),
        ],
      ),
    ),
  );
}

class _LeftHalf extends CustomClipper<Rect> {
  const _LeftHalf();
  @override
  Rect getClip(Size size) => Rect.fromLTWH(0, 0, size.width / 2, size.height);
  @override
  bool shouldReclip(_LeftHalf old) => false;
}
