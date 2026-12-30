// The update check (user 2026-12-11: "checks for new updates on first launch and shares a pop up so they can update
// it automatically"). Once each time the app opens, never on a timer (the PC app's rule), and never over a live
// stream: an offer waits until Go Live ends.
//
// Android, Google Play copy: Google Play's own in-app update. "Update Now" hands over to Play, which downloads,
//   installs and reopens the app. Website/test APKs can't be updated by Play, so they never ask.
// iPhone, App Store copy: the App Store's newest version for this app; "Update Now" opens its App Store page (Apple
//   doesn't let an app install itself). TestFlight copies never ask: TestFlight updates its testers itself.
// Looks on every open (Play's own check is cheap), so a build that came out an hour ago is offered on the next open.
// It looks while the opening logos show, and a newer copy found by then is the third opening page (user 2026-12-30).
// A slower answer gets the pop-up.
// Later keeps that one build quiet until tomorrow; a newer build is still offered. Menu > Updates always answers.
import 'dart:async';
import 'dart:convert';
import 'dart:io';

import 'package:flutter/foundation.dart';
import 'package:flutter/services.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:in_app_update/in_app_update.dart';
import 'package:material_ui/material_ui.dart';
import 'package:url_launcher/url_launcher.dart';

import 'feel.dart';
import 'golive/phone_live.dart' show phoneLive;
import 'log.dart';
import 'ui/raised.dart';
import 'ui/theme.dart';
import 'ui/tip.dart' show store;
import 'whats_new.dart' show appVersion;
import 'i18n.dart';

const iosBundleId = 'com.slothbloom.sprigcastCompanion';
const appStoreId = '6845812958';
const _storefront = MethodChannel('sprigcast/storefront');

/// What the check found: nothing, or a newer copy and how to get it.
class UpdateOffer {
  const UpdateOffer({required this.version, required this.go});

  /// "Version 0.2.0" (iPhone) or "Build 10240" (Play only tells the build number).
  final String version;

  /// Starts the update; answers what to tell the streamer when it couldn't.
  final Future<String?> Function() go;
}

/// Ways to look, swappable in tests.
class UpdateSources {
  const UpdateSources({this.android = _playOffer, this.ios = _appStoreOffer});
  final Future<UpdateOffer?> Function() android;
  final Future<UpdateOffer?> Function() ios;
}

/// The build Later was tapped on and that day ("Build 10313|2026-12-12"), kept on the phone.
class UpdateDays {
  const UpdateDays();
  static const _key = 'update.laterOn';
  Future<String?> read() => const FlutterSecureStorage().read(key: _key).catchError((_) => null);
  Future<void> write(String day) => const FlutterSecureStorage().write(key: _key, value: day).catchError((_) {});
}

bool _checked = false;

@visibleForTesting
void resetUpdateCheck() => _checked = false;

/// Looks once per app open and asks when there's a newer copy: on the opening pages if they still show ([onOpening]
/// answers what was tapped, or null when they can't take it), else in the pop-up. [platform] and [storeName] only
/// change in tests.
Future<void> checkForUpdate(
  BuildContext context, {
  TargetPlatform? platform,
  String storeName = store,
  UpdateSources sources = const UpdateSources(),
  UpdateDays days = const UpdateDays(),
  DateTime Function() now = DateTime.now,
  Future<String?> Function(UpdateOffer)? onOpening,
}) async {
  if (_checked || !feel.tellUpdates) return;
  _checked = true;
  final look = _lookFor(platform, storeName, sources);
  if (look == null) {
    PhoneLog.add('update check: skipped (${storeName.isEmpty ? 'website or test copy' : storeName})');
    return;
  }
  final found = await _look(look);
  final offer = found.offer;
  if (offer == null) return;
  final quiet = '${offer.version}|${now().toIso8601String().substring(0, 10)}';
  if (await days.read() == quiet) {
    PhoneLog.add('update check: Later was tapped on ${offer.version} today');
    return;
  }
  final opening = await onOpening?.call(offer);
  if (opening != null) {
    if (opening == 'later') await days.write(quiet);
    return;
  }
  if (!context.mounted) return;
  // never over a stream: wait until Go Live ends
  final live = phoneLive;
  if (live.live || live.starting) {
    final done = Completer<void>();
    void watch() {
      if (!live.live && !live.starting && !done.isCompleted) done.complete();
    }

    live.addListener(watch);
    await done.future;
    live.removeListener(watch);
    if (!context.mounted) return;
  }
  if (await showUpdateOffer(context, offer) == 'later') await days.write(quiet);
}

Future<UpdateOffer?> Function()? _lookFor(TargetPlatform? platform, String storeName, UpdateSources sources) {
  final p = platform ?? defaultTargetPlatform;
  return p == TargetPlatform.android && storeName == 'play'
      ? sources.android
      : p == TargetPlatform.iOS && storeName == 'appstore'
      ? sources.ios
      : null;
}

/// Play's answer for a copy it didn't install (Install Error(-10): "The app is not owned by any user on this device").
bool _notFromPlay(Object e) =>
    e is PlatformException && RegExp(r'\(-10\)|not owned').hasMatch('${e.message} ${e.details}');

/// Looks once: ok false when the store couldn't be reached, stranger when the store didn't install this copy.
Future<({bool ok, bool stranger, UpdateOffer? offer})> _look(Future<UpdateOffer?> Function() look) async {
  UpdateOffer? offer;
  try {
    offer = await look();
  } catch (e) {
    final stranger = _notFromPlay(e);
    PhoneLog.add(stranger ? 'update check: this copy is not from Google Play' : 'update check: could not look: $e');
    return (ok: false, stranger: stranger, offer: null);
  }
  PhoneLog.add('update check: ${offer == null ? 'up to date' : 'found ${offer.version}'}');
  return (ok: true, stranger: false, offer: offer);
}

/// Menu > Updates: looks right away and answers in words, or shows the pop-up (then answers null).
Future<String?> checkForUpdateNow(
  BuildContext context, {
  TargetPlatform? platform,
  String storeName = store,
  UpdateSources sources = const UpdateSources(),
}) async {
  final p = platform ?? defaultTargetPlatform;
  final look = _lookFor(p, storeName, sources);
  if (look == null) {
    PhoneLog.add('update check (menu): test copy');
    return p == TargetPlatform.iOS
        ? t('This Copy Is Updated By TestFlight Or Xcode, Not The App Store.')
        : t("This Is A Test Copy, So Google Play Can't Update It.");
  }
  final found = await _look(look);
  if (found.stranger) return t("This Copy Isn't From Google Play. Install It From There To Get Updates.");
  if (!found.ok) {
    return p == TargetPlatform.iOS
        ? t("Couldn't Reach The App Store. Try Again Later.")
        : t("Couldn't Reach Google Play. Try Again Later.");
  }
  if (found.offer == null) return t('You Have The Newest Version.');
  if (context.mounted) await showUpdateOffer(context, found.offer!);
  return null;
}

/// The brand pop-up: what's ready, Update Now (blue "use it now" job) and Later (answers 'later').
Future<String?> showUpdateOffer(BuildContext context, UpdateOffer offer) => showModalBottomSheet<String>(
  context: context,
  isScrollControlled: true,
  backgroundColor: Colors.transparent,
  builder: (context) => _UpdateSheet(offer: offer),
);

class _UpdateSheet extends StatelessWidget {
  const _UpdateSheet({required this.offer});
  final UpdateOffer offer;

  @override
  Widget build(BuildContext context) => Container(
    key: const Key('updateSheet'),
    constraints: const BoxConstraints(maxWidth: 560),
    padding: const EdgeInsets.fromLTRB(16, 16, 16, 16),
    decoration: ShapeDecoration(color: Canopy.panel, shape: sheetShape),
    child: SafeArea(
      top: false,
      child: UpdateAsk(offer: offer, onDone: (said) => Navigator.pop(context, said)),
    ),
  );
}

/// What's ready, Update Now and Later. [onDone] gets 'updating' or 'later'. [page]: the third opening page, in the
/// middle under a big picture.
class UpdateAsk extends StatefulWidget {
  const UpdateAsk({super.key, required this.offer, required this.onDone, this.page = false});
  final UpdateOffer offer;
  final ValueChanged<String> onDone;
  final bool page;

  @override
  State<UpdateAsk> createState() => _UpdateAskState();
}

class _UpdateAskState extends State<UpdateAsk> {
  bool going = false;
  String? problem;

  Future<void> _go() async {
    Buzz.lightImpact();
    setState(() {
      going = true;
      problem = null;
    });
    final why = await widget.offer.go();
    PhoneLog.add('update check: Update Now ${why == null ? 'handed over' : 'failed: $why'}');
    if (!mounted) return;
    if (why == null) {
      widget.onDone('updating');
    } else {
      setState(() {
        going = false;
        problem = why;
      });
    }
  }

  @override
  Widget build(BuildContext context) {
    final ios = defaultTargetPlatform == TargetPlatform.iOS;
    final page = widget.page, align = page ? TextAlign.center : TextAlign.start;
    final title = Text(
      t('Update Ready'),
      textAlign: align,
      style: TextStyle(fontWeight: FontWeight.w800, fontSize: page ? 26 : 20, color: Canopy.bright),
    );
    return Column(
      mainAxisSize: MainAxisSize.min,
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        if (page) ...[
          Icon(Icons.system_update_rounded, color: Canopy.apply.fill, size: 72),
          const SizedBox(height: 14),
          title,
        ] else
          Row(
            children: [
              Icon(Icons.system_update_rounded, color: Canopy.apply.fill, size: 26),
              const SizedBox(width: 10),
              Expanded(child: title),
            ],
          ),
        const SizedBox(height: 6),
        Text(
          t('{0} of SprigCast Companion is out. {1}', [
            widget.offer.version,
            ios ? t('Update Now opens the App Store.') : t('Update Now downloads it and reopens the app.'),
          ]),
          textAlign: align,
          style: TextStyle(color: Canopy.text, fontSize: 15),
        ),
        if (problem != null) ...[
          const SizedBox(height: 8),
          Text(
            problem!,
            textAlign: align,
            style: TextStyle(color: Canopy.bad, fontSize: 14, fontWeight: FontWeight.w600),
          ),
        ],
        SizedBox(height: page ? 24 : 14),
        CanopyButton.job(
          Canopy.apply,
          key: const Key('updateNow'),
          label: going ? t('Starting…') : t('Update Now'),
          onTap: going ? null : _go,
        ),
        const SizedBox(height: 8),
        CanopyButton(
          key: const Key('updateLater'),
          label: t('Later'),
          onTap: () {
            PhoneLog.add('update check: Later');
            widget.onDone('later');
          },
        ),
      ],
    );
  }
}

/// Google Play: is a newer copy waiting? Only works for a copy Play installed (closed testing or the store).
Future<UpdateOffer?> _playOffer() async {
  final info = await InAppUpdate.checkForUpdate().timeout(const Duration(seconds: 10));
  // an update Play already started (the app closed mid-way): offer to finish it
  final waiting =
      info.updateAvailability == UpdateAvailability.updateAvailable ||
      info.updateAvailability == UpdateAvailability.developerTriggeredUpdateInProgress;
  if (!waiting || !(info.immediateUpdateAllowed || info.flexibleUpdateAllowed)) return null;
  return UpdateOffer(
    version: t('Build {0}', [info.availableVersionCode ?? t('new')]),
    go: () async {
      try {
        if (info.immediateUpdateAllowed) {
          // Play's own full-screen update: downloads, installs and reopens the app
          final r = await InAppUpdate.performImmediateUpdate();
          return r == AppUpdateResult.success ? null : _playWhy(r);
        }
        final r = await InAppUpdate.startFlexibleUpdate();
        if (r != AppUpdateResult.success) return _playWhy(r);
        await InAppUpdate.completeFlexibleUpdate(); // installs and reopens the app
        return null;
      } catch (e) {
        return t("Couldn't Start the Update: {0}", [e]);
      }
    },
  );
}

String _playWhy(AppUpdateResult r) => switch (r) {
  AppUpdateResult.userDeniedUpdate => t('Update Cancelled. You Can Update Any Time From Google Play.'),
  _ => t("Google Play Couldn't Update It. Try Again From Google Play."),
};

/// The App Store: the newest version Apple lists for this app, compared with ours. Hawthorn's storefront "install"
/// says where this copy came from: only an App Store copy asks (TestFlight updates its testers, Xcode copies are ours).
Future<UpdateOffer?> _appStoreOffer() async {
  final install = await _storefront.invokeMapMethod<String, dynamic>('install').catchError((_) => null);
  final from = '${install?['from'] ?? 'unknown'}';
  if (from != 'appstore') {
    PhoneLog.add('update check: $from copy, no App Store check');
    return null;
  }
  final country = await _storefront.invokeMethod<String>('countryCode').catchError((_) => null);
  final mine = '${install?['version'] ?? appVersion}';
  final newest = await appStoreVersion(country: country);
  if (newest == null || !isNewer(newest, mine)) return null;
  final page = '${install?['storeUrl'] ?? 'https://apps.apple.com/app/id$appStoreId'}';
  return UpdateOffer(
    version: t('Version {0}', [newest]),
    go: () async {
      final opened = await launchUrl(Uri.parse(page), mode: LaunchMode.externalApplication).catchError((_) => false);
      return opened ? null : t("Couldn't Open the App Store.");
    },
  );
}

/// Apple's public lookup for this app's newest version, or null when it isn't listed (yet) or can't be reached.
Future<String?> appStoreVersion({String? country, HttpClient Function() http = HttpClient.new}) async {
  final c = (country ?? '').toUpperCase();
  final cc = c.length == 2 ? c.toLowerCase() : _alpha2[c] ?? 'us';
  final client = http();
  try {
    final req = await client
        .getUrl(Uri.parse('https://itunes.apple.com/lookup?bundleId=$iosBundleId&country=$cc'))
        .timeout(const Duration(seconds: 10));
    final res = await req.close().timeout(const Duration(seconds: 10));
    final body = await res.transform(utf8.decoder).join();
    final results = (jsonDecode(body) as Map)['results'] as List? ?? const [];
    return results.isEmpty ? null : '${(results.first as Map)['version']}';
  } finally {
    client.close(force: true);
  }
}

/// The storefront channel answers 3-letter codes; Apple's lookup wants 2 letters. Unknown: the US store.
const _alpha2 = {'USA': 'us', 'GBR': 'gb', 'CAN': 'ca', 'AUS': 'au', 'DEU': 'de', 'FRA': 'fr', 'PHL': 'ph'};

/// "0.2.0" newer than "0.1.0"? Compares each number; missing parts count as 0.
bool isNewer(String a, String b) {
  List<int> parts(String v) => v.split('.').map((p) => int.tryParse(p.trim()) ?? 0).toList();
  final x = parts(a), y = parts(b);
  for (var i = 0; i < (x.length > y.length ? x.length : y.length); i++) {
    final p = i < x.length ? x[i] : 0, q = i < y.length ? y[i] : 0;
    if (p != q) return p > q;
  }
  return false;
}
