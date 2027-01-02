// Go Live's helpers: starting the phone's own stream, the Slow Upload and warnings sheets, and Hide Pop-ups. Going
// live itself is on the Stream tab (stream_tab.dart, Petal's layout 1).
import 'package:flutter/services.dart' show DeviceOrientation, SystemChrome;
import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:material_ui/material_ui.dart';

import '../api/model.dart';
import '../i18n.dart';
import '../ui/kit.dart';
import '../ui/theme.dart';
import 'live_screens.dart' show LiveScreen, showScreenWarning;
import 'net_check.dart';
import 'own_chat.dart';
import 'phone_details.dart';
import 'phone_live.dart';
import 'stream_tab.dart';

/// Hide pop-ups while the phone's screen is on stream (Android).
class HidePopups {
  static const _key = 'screen.hidePopups';
  static final on = ValueNotifier(false);

  static Future<void> load() async =>
      on.value = await const FlutterSecureStorage().read(key: _key).catchError((_) => null) == 'on';

  static void set(bool v) {
    on.value = v;
    const FlutterSecureStorage().write(key: _key, value: v ? 'on' : 'off').catchError((_) {});
  }
}

const anyWay = [DeviceOrientation.portraitUp, DeviceOrientation.landscapeLeft, DeviceOrientation.landscapeRight];

/// Starts the phone's own stream and opens its live screen in place of the page on top. Answers why it couldn't, or
/// null when it's on its way.
Future<String?> goLiveOnPhone(
  BuildContext context, {
  GoSetup? setup,
  PhoneLive? live,
  CompanionModel? model,
  bool stay = false,
}) async {
  final s = setup ?? goSetup, l = live ?? phoneLive;
  final nav = Navigator.of(context), whole = Navigator.of(context, rootNavigator: true);
  final screen = !GoSetup.camerasOnly(s.source);
  final missing = await l.allow(s.source);
  if (missing != null) return missing;
  if (!context.mounted) return null;
  if (screen && !s.screenWarned && (!await showScreenWarning(context, s) || !context.mounted)) return '';
  // user 2026-12-10: every stream is one landscape box, whichever way the phone is held; the picture fits inside it
  // (soft blurred sides) and Camera follows turns, so the whole picture is always on stream
  try {
    await l.start(s, upright: false, hidePopups: HidePopups.on.value && screen);
  } catch (e) {
    return '$e';
  }
  // a phone stream reads its own chat (user 2026-12-10); a PC stream's chat comes over the link instead
  final details = PhoneDetails(s);
  ownChat
    ..clear()
    ..twitchCount = details.twitchViewers
    ..start(s.chatToRead, youtube: details.youtubeChatToken);
  model?.checkChatNow(); // the PC's chat finds the phone's stream now, not in a minute or three
  // iPhone Screen turns freely: iOS's own Start Broadcast sheet is still up and a landscape lock squeezed it into a
  // thin strip (Hawthorn 2026-12-11); the stream is one landscape box either way
  SystemChrome.setPreferredOrientations(!screen || GoSetup.iPhone ? anyWay : const [DeviceOrientation.landscapeLeft]);
  if (!nav.mounted) return null;
  final page = MaterialPageRoute<void>(
    builder: (_) => LiveScreen(live: l, setup: s, model: model),
  );
  // from one side of an open fold: the live screen takes both
  if (nav != whole) {
    if (!stay) nav.pop();
    whole.push(page);
    return null;
  }
  // from the Stream tab the live screen goes over it (the tab is still there when the stream ends); from a sheet it
  // takes the sheet's place
  stay ? nav.push(page) : nav.pushReplacement(page);
  return null;
}

/// Go Live from anywhere in the app: the Stream tab (Petal's layout 1; the Go Live sheet went). Over another page,
/// back to the tabs first; with no tabs under it, the Stream tab as a page of its own.
Future<void> showGoLive(BuildContext context, CompanionModel? model, {String? problem}) async {
  goSetup.only = null; // a hand-off's places only
  if (openStreamTab case final open?) {
    Navigator.of(context).popUntil((r) => r.isFirst);
    open(problem: problem);
    return;
  }
  await openPage(
    context,
    KitPage(
      title: t('Stream'),
      child: StreamTab(model: model, problem: problem),
    ),
  );
}

/// Slow Upload: what the phone has against what the places need, and three ways out.
Future<void> showSlowUpload(BuildContext context, GoSetup setup, {VoidCallback? onGo, NetCheck? net}) {
  final n = net ?? netCheck;
  return showKitSheet<void>(
    context,
    (context) => ListenableBuilder(
      listenable: Listenable.merge([setup, n]),
      builder: (context, _) {
        final up = n.mbps ?? 0;
        final places = setup.picked;
        final need = needsMbps(goQuality(setup.quality).kbps, places.length);
        final best = bestFor(up, places.length, n.network);
        final fewer = places.length > 1 ? places.last : null;
        final fine = up >= need;
        void done() => Navigator.pop(context);
        return KitSheet(
          leading: const KitTile(Icons.hourglass_bottom_rounded, Canopy.standBy),
          title: fine ? t('Your Upload Fits Now') : t('Slow Upload'),
          closeLabel: t('Close'),
          bottom: fine || onGo == null
              ? null
              : TextButton(
                  key: const Key('goAnyway'),
                  onPressed: () {
                    done();
                    onGo();
                  },
                  child: Text(
                    t('Go Live Anyway'),
                    style: TextStyle(fontWeight: FontWeight.w800, fontSize: 16, color: Canopy.text),
                  ),
                ),
          children: [
            ListCard(
              children: [
                Padding(
                  padding: EdgeInsets.symmetric(horizontal: small(context) ? 14 : 18, vertical: 14),
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.stretch,
                    children: [
                      // side by side, or what's needed on its own line where both don't fit
                      Wrap(
                        alignment: WrapAlignment.spaceBetween,
                        crossAxisAlignment: WrapCrossAlignment.center,
                        spacing: 12,
                        runSpacing: 2,
                        children: [
                          Text(
                            n.running ? t('Testing…') : t('You have {0} Mbps', [decimal(up, up >= 10 ? 0 : 1)]),
                            style: TextStyle(fontWeight: FontWeight.w800, fontSize: 16, color: Canopy.bright),
                          ),
                          Text(
                            places.length == 1
                                ? t('1 place needs {0}', ['$need Mbps'])
                                : t('{0} places need {1}', [places.length, '$need Mbps']),
                            style: TextStyle(fontWeight: FontWeight.w700, fontSize: 13.5, color: Canopy.muted),
                          ),
                        ],
                      ),
                      const SizedBox(height: 10),
                      ClipRRect(
                        borderRadius: BorderRadius.circular(6),
                        child: LinearProgressIndicator(
                          value: n.running ? null : (up / need).clamp(0, 1),
                          minHeight: 11,
                          color: fine ? Canopy.save.fill : Canopy.warn,
                          backgroundColor: Canopy.chrome,
                        ),
                      ),
                      const SizedBox(height: 8),
                      Text(
                        fine ? t("You're good to go.") : t('Viewers may see stutters unless you pick a fix.'),
                        style: TextStyle(fontWeight: FontWeight.w700, fontSize: 13.5, color: Canopy.muted),
                      ),
                    ],
                  ),
                ),
              ],
            ),
            Group(
              label: t('Pick A Fix'),
              keep: true,
              child: ListCard(
                children: [
                  if (!fine && best.quality.kbps < goQuality(setup.quality).kbps)
                    KitRow(
                      key: const Key('fixLighter'),
                      title: t('Go Lighter'),
                      sub: best.fits
                          ? t('{0} at {1} fps · fits your upload', [best.quality.label, best.quality.fps])
                          : t('{0} at {1} fps · the lightest there is', [best.quality.label, best.quality.fps]),
                      keepSub: true,
                      trailing: SmallButton(
                        label: t('Use'),
                        job: Canopy.save,
                        onTap: () => setup.setQuality(best.quality.id),
                      ),
                    ),
                  if (!fine && fewer != null)
                    KitRow(
                      key: const Key('fixFewer'),
                      title: t('Skip {0} This Time', [fewer.name]),
                      sub: t('One place less to send to'),
                      trailing: SmallButton(label: t('Use'), onTap: () => setup.setOn(fewer.id, false)),
                    ),
                  KitRow(
                    key: const Key('fixTest'),
                    title: n.running ? t('Testing…') : t('Test Again'),
                    sub: t('Takes a few seconds and sends 3 MB'),
                    onTap: n.running ? null : () => n.run(force: true),
                  ),
                ],
              ),
            ),
          ],
        );
      },
    ),
  );
}

/// SprigCast's own warnings before a stream or a recording, with a quiet way to go ahead.
Future<void> showWarnings(BuildContext context, String title, List<String> warnings, VoidCallback onGo) =>
    showKitSheet<void>(
      context,
      (context) => KitSheet(
        leading: const KitTile(Icons.healing_rounded, Canopy.standBy),
        title: title,
        closeLabel: t('Close'),
        bottom: BigButton(
          key: const Key('warningsGo'),
          label: t('Go Ahead Anyway'),
          onTap: () {
            Navigator.pop(context);
            onGo();
          },
        ),
        children: [
          ListCard(
            children: [
              for (final w in warnings)
                Padding(
                  padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 12),
                  child: Text(
                    w,
                    style: TextStyle(fontWeight: FontWeight.w700, fontSize: 15, height: 1.35, color: Canopy.text),
                  ),
                ),
            ],
          ),
        ],
      ),
    );
