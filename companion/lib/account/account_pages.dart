// The account's screens (Petal phone-07/v3/account, user "looks good" 2027-01-01): the row at the top of Me, the
// sign-in with the PC's code, the Account page and its five pages, both deletes, and the notice after a delete.
import 'dart:async';
import 'dart:io';

import 'package:flutter/foundation.dart' show defaultTargetPlatform;
import 'package:flutter/services.dart';
import 'package:material_ui/material_ui.dart';
import 'package:mobile_scanner/mobile_scanner.dart';
import 'package:path_provider/path_provider.dart';
import 'package:share_plus/share_plus.dart';
import 'package:url_launcher/url_launcher.dart';

import '../i18n.dart';
import '../feel.dart';
import '../log.dart';
import '../ui/form.dart' show tabletScreen, thisDevice;
import '../ui/kit.dart';
import '../ui/pair_screen.dart' show ScanFrame;
import '../ui/theme.dart';
import 'account.dart';

final privacyUrl = Uri.parse('https://slothbloom.com/privacy-policy');

/// "2:14 PM", "Yesterday, 2:14 PM" or "Dec 30, 2:14 PM", in the phone's own way of writing times.
String whenWords(BuildContext context, int epoch, {DateTime? now}) {
  final d = DateTime.fromMillisecondsSinceEpoch(epoch * 1000);
  final n = now ?? DateTime.now();
  final l = MaterialLocalizations.of(context);
  final time = l.formatTimeOfDay(
    TimeOfDay.fromDateTime(d),
    alwaysUse24HourFormat: MediaQuery.alwaysUse24HourFormatOf(context),
  );
  final day = DateTime(d.year, d.month, d.day), today = DateTime(n.year, n.month, n.day);
  final days = today.difference(day).inDays;
  if (days == 0) return t('Today, {0}', [time]);
  if (days == 1) return t('Yesterday, {0}', [time]);
  if (days == -1) return t('Tomorrow, {0}', [time]);
  return t('{0}, {1}', [l.formatShortMonthDay(d), time]);
}

/// When a device was last used, by the day (the service keeps only the day): "Used today", "Used Dec 12".
String usedWords(BuildContext context, int epoch, {DateTime? now}) {
  final d = DateTime.fromMillisecondsSinceEpoch(epoch * 1000);
  final n = now ?? DateTime.now();
  final days = DateTime(n.year, n.month, n.day).difference(DateTime(d.year, d.month, d.day)).inDays;
  if (days <= 0) return t('Used today');
  if (days == 1) return t('Used yesterday');
  return t('Used {0}', [MaterialLocalizations.of(context).formatShortMonthDay(d)]);
}

/// The same words for what the app runs on: a phone, an iPad or an Android tablet.
String onDevice(String phone, {required String ipad, required String tablet}) {
  if (!tabletScreen()) return phone;
  return defaultTargetPlatform == TargetPlatform.iOS ? ipad : tablet;
}

/// Where a thing is on the PC ("Settings > Account > Sign In a Phone") with each step kept whole on one line, so a
/// wrap only ever falls between steps.
String pathWords(String path) =>
    path.split(' > ').map((step) => step.replaceAll(' ', '\u00A0')).join('\u00A0> ').replaceFirst(':\u00A0', ': ');

/// A device's kind as words: never a model or a name.
String kindWords(String kind, {bool here = false}) {
  if (here) return thisDevice();
  return switch (kind) {
    'android' => t('Android Phone'),
    'iphone' => t('iPhone'),
    'ipad' => t('iPad'),
    'windows' => t('Windows PC'),
    'mac' => t('Mac'),
    'linux' => t('Linux PC'),
    _ => t('Other Device'),
  };
}

IconData kindIcon(String kind) => switch (kind) {
  'android' || 'iphone' => Icons.smartphone_outlined,
  'ipad' => Icons.tablet_mac_outlined,
  'windows' || 'linux' => Icons.computer_outlined,
  'mac' => Icons.laptop_mac_outlined,
  _ => Icons.devices_other_outlined,
};

/// A PC backup's garden ("Garden: Main" since build 17); older backups held every garden.
String gardenName(Map<String, dynamic> b) {
  final l = '${b['label'] ?? ''}';
  return l.startsWith('Garden: ') && l.length > 8 ? l.substring(8) : t('All Gardens');
}

/// "Stays on This Phone", or "This Tablet" on a tablet.
String staysHere() =>
    onDevice(t('Stays on This Phone'), ipad: t('Stays on This iPad'), tablet: t('Stays on This Tablet'));

/// Two lists side by side, each under its heading, one thing a line after a dot (green dots on the left: what's kept).
class TwoLists extends StatelessWidget {
  const TwoLists({
    super.key,
    required this.left,
    required this.leftItems,
    required this.right,
    required this.rightItems,
  });
  final String left, right;
  final List<String> leftItems, rightItems;

  @override
  Widget build(BuildContext context) {
    final tight = small(context);
    Widget col(String head, List<String> items, Color dot) => Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Text(
          head,
          style: TextStyle(color: Canopy.bright, fontWeight: FontWeight.w800, fontSize: tight ? 13.5 : 15),
        ),
        SizedBox(height: tight ? 2 : 5),
        for (final i in items)
          Padding(
            padding: EdgeInsets.symmetric(vertical: tight ? 1.5 : 3.5),
            child: Row(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Container(
                  width: 6,
                  height: 6,
                  margin: EdgeInsets.only(top: tight ? 6 : 7, right: 8),
                  decoration: BoxDecoration(color: dot, shape: BoxShape.circle),
                ),
                Expanded(
                  child: Text(
                    i,
                    style: TextStyle(color: Canopy.text, fontWeight: FontWeight.w700, fontSize: tight ? 13 : 14.5),
                  ),
                ),
              ],
            ),
          ),
      ],
    );
    return ListCard(
      children: [
        Padding(
          padding: EdgeInsets.symmetric(horizontal: tight ? 14 : 18, vertical: tight ? 8 : 14),
          child: Row(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Expanded(child: col(left, leftItems, Canopy.accent)),
              SizedBox(width: tight ? 10 : 16),
              Expanded(child: col(right, rightItems, Canopy.muted)),
            ],
          ),
        ),
      ],
    );
  }
}

Icon _line(IconData i, {double size = 26, Color? color}) => Icon(i, size: size, color: color ?? Canopy.bright);

/// The account's picture: the one it picked, else the first letter; the sloth when signed out.
class AccountPicture extends StatelessWidget {
  const AccountPicture({super.key, required this.size});
  final double size;

  @override
  Widget build(BuildContext context) {
    final a = account;
    final url = a.signedIn ? a.pictureUrl : null;
    final Widget inside;
    if (!a.signedIn) {
      return Container(
        width: size,
        height: size,
        decoration: const BoxDecoration(color: Color(0xFF2F6B4D), shape: BoxShape.circle),
        padding: EdgeInsets.fromLTRB(size * 0.06, size * 0.09, size * 0.06, size * 0.03),
        child: Image.asset('assets/brand/account-sloth.webp', fit: BoxFit.contain),
      );
    } else if (url != null) {
      inside = Image.network(
        url,
        fit: BoxFit.cover,
        cacheWidth: (size * 3).round(),
        errorBuilder: (_, _, _) => _letter(a.name, size),
      );
    } else {
      inside = _letter(a.name, size);
    }
    return ClipOval(
      child: SizedBox(width: size, height: size, child: inside),
    );
  }

  static Widget _letter(String name, double size) => Container(
    color: Canopy.details,
    alignment: Alignment.center,
    child: Text(
      name.isEmpty ? '?' : name.characters.first.toUpperCase(),
      style: TextStyle(color: Colors.white, fontWeight: FontWeight.w800, fontSize: size * 0.44),
    ),
  );
}

// Me -----------------------------------------------------------------------------------------------------------

/// The first row of Me: "SprigCast Account · Optional", or the account's name and its last backup.
class AccountRow extends StatelessWidget {
  const AccountRow({super.key, this.picked = false});
  final bool picked;

  @override
  Widget build(BuildContext context) => ListenableBuilder(
    listenable: account,
    builder: (context, _) {
      final a = account;
      final pic = AccountPicture(size: small(context) ? 42 : 48);
      if (!a.signedIn) {
        final lost = a.ended == Ended.ranOut || a.ended == Ended.elsewhere;
        return KitRow(
          key: const Key('meAccount'),
          picked: picked,
          leading: pic,
          title: t('SprigCast Account'),
          sub: lost ? t('Signed out. Scan the code again.') : t('Optional'),
          subColor: lost ? Canopy.warn : null,
          big: true,
          onTap: () => openPage(context, const AccountIntroPage()),
        );
      }
      final b = a.phoneBackup;
      final failed = a.backupFailed != null;
      return KitRow(
        key: const Key('meAccount'),
        picked: picked,
        leading: pic,
        title: a.name.isEmpty ? t('SprigCast Account') : a.name,
        titleLines: 2,
        sub: failed
            ? t("Backup didn't work")
            : b == null
            ? t('Not backed up yet')
            : t('Backed up {0}', [_shortWhen(context, (b['made'] as num).toInt())]),
        subColor: failed ? Canopy.warn : (b == null ? null : Canopy.accent),
        big: true,
        onTap: () => openPage(context, const AccountPage()),
      );
    },
  );

  static String _shortWhen(BuildContext context, int epoch) {
    final w = whenWords(context, epoch);
    final today = t('Today, {0}', ['']);
    return w.startsWith(today) ? w.substring(today.length) : w;
  }
}

/// Signed out: what the account is for, and the way in.
class AccountIntroPage extends StatelessWidget {
  const AccountIntroPage({super.key});

  @override
  Widget build(BuildContext context) {
    final tight = small(context);
    return KitPage(
      title: t('SprigCast Account'),
      bottom: Column(
        mainAxisSize: MainAxisSize.min,
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          BigButton(
            key: const Key('accountScan'),
            label: t('Scan the Code on Your PC'),
            icon: Icons.qr_code_scanner_rounded,
            job: Canopy.save,
            onTap: () => signInPhone(context),
          ),
          const SizedBox(height: 8),
          Text(
            pathWords(t('On your PC: Settings > Account > Sign In a Phone')),
            textAlign: TextAlign.center,
            style: TextStyle(color: Canopy.muted, fontWeight: FontWeight.w700, fontSize: 13.5),
          ),
        ],
      ),
      child: EvenPage(
        spread: MainAxisAlignment.spaceEvenly,
        children: [
          Column(
            children: [
              AccountPicture(size: tight ? 76 : 108),
              SizedBox(height: tight ? 8 : 14),
              // one line: on a small iPhone "PC" was left alone on a second one
              FittedBox(
                fit: BoxFit.scaleDown,
                child: Text(
                  t('One Account, Phone and PC'),
                  style: TextStyle(fontWeight: FontWeight.w800, fontSize: tight ? 20 : 24, color: Canopy.bright),
                ),
              ),
              const SizedBox(height: 4),
              Text(
                t('Optional. Everything works without it.'),
                textAlign: TextAlign.center,
                style: TextStyle(fontWeight: FontWeight.w700, fontSize: 15, color: Canopy.muted),
              ),
            ],
          ),
          ListCard(
            children: [
              KitRow(
                leading: _line(Icons.smartphone_outlined),
                title: t('New phone, same setup'),
                sub: t('Places, cards, titles and effects come back'),
                keepSub: true,
              ),
              KitRow(
                leading: _line(Icons.computer_outlined),
                title: t('Check on your PC backups'),
                sub: t('See when your garden was last saved'),
                keepSub: true,
              ),
              KitRow(
                leading: _line(Icons.devices_outlined),
                title: t('Lost your phone?'),
                sub: t('Sign it out from any other device'),
                keepSub: true,
              ),
            ],
          ),
        ],
      ),
    );
  }
}

// Signing in ------------------------------------------------------------------------------------------------------

/// Scan or type the PC's code, then wait for its Allow. Opens the Account page once it's in.
Future<void> signInPhone(BuildContext context) async {
  final nav = Navigator.of(context);
  final ok = await showKitSheet<bool>(context, (_) => const SignInSheet());
  if (ok == true && nav.mounted) {
    // the intro page gives way to the account
    nav.pop();
    if (nav.mounted) await openPage(nav.context, const AccountPage());
  }
}

enum _Step { code, waiting, denied }

class SignInSheet extends StatefulWidget {
  const SignInSheet({super.key, this.camera = true, this.showStep, this.cameraStandIn});

  /// Tests have no camera.
  final bool camera;

  /// For pictures: opens on waiting, denied or ranOut.
  @visibleForTesting
  final String? showStep;

  /// For pictures: in the camera's place (a test has no camera).
  @visibleForTesting
  final Widget? cameraStandIn;

  @override
  State<SignInSheet> createState() => _SignInSheetState();
}

class _SignInSheetState extends State<SignInSheet> {
  final _typed = TextEditingController();
  var _step = _Step.code;
  String? _note;
  bool _busy = false, _open = true;
  String? _code;

  @override
  void initState() {
    super.initState();
    switch (widget.showStep) {
      case 'waiting':
        _step = _Step.waiting;
      case 'denied':
        _step = _Step.denied;
      case 'ranOut':
        _note = 'That code ran out. Get a new one on your PC.'; // (read in the language when drawn)
        _typed.text = 'K7PM4RTW';
        _code = 'K7PM4RTW';
    }
  }

  @override
  void dispose() {
    _open = false; // the wait stops asking
    _typed.dispose();
    super.dispose();
  }

  Future<void> _try(String code) async {
    if (_busy) return;
    setState(() {
      _busy = true;
      _note = null;
      _code = code;
    });
    final c = await account.claim(code);
    if (!mounted) return;
    if (c.claim == null) {
      setState(() {
        _busy = false;
        _note = switch (c.error) {
          'ran_out' => t('That code ran out. Get a new one on your PC.'),
          'used' => t('That code was already used. Make a new one.'),
          'slow_down' => t('Too many tries. Wait a minute, then try again.'),
          'unreached' => t("Couldn't reach SprigCast. Check your connection."),
          _ => t("That code didn't work. Check it on your PC."),
        };
      });
      // no connection says nothing about the code: it may be scanned again in a moment
      if (c.error == 'unreached') {
        Timer(const Duration(seconds: 3), () {
          if (mounted && _code == code) _code = null;
        });
      }
      return;
    }
    setState(() {
      _busy = false;
      _step = _Step.waiting;
    });
    final r = await account.wait(c.claim!, open: () => _open && mounted);
    if (!mounted) return;
    switch (r) {
      case 'allowed':
        Buzz.lightImpact();
        Navigator.pop(context, true);
      case 'denied':
        setState(() => _step = _Step.denied);
      case 'stopped':
        break;
      default:
        setState(() {
          _step = _Step.code;
          _typed.clear();
          _note = r == 'used'
              ? t('That code was already used. Make a new one.')
              : t('That code ran out. Get a new one on your PC.');
        });
    }
  }

  void _scanned(BarcodeCapture cap) {
    if (_busy || _step != _Step.code) return;
    for (final b in cap.barcodes) {
      final code = readCode(b.rawValue ?? '');
      // the camera still looks at a code that didn't work: once is enough (the service stops after 5 wrong tries)
      if (code != null && code != _code) {
        Buzz.selectionClick();
        unawaited(_try(code));
        return;
      }
    }
  }

  @override
  Widget build(BuildContext context) {
    final tight = small(context);
    if (_step == _Step.waiting) {
      return KitSheet(
        title: t('Press Allow on Your PC'),
        head: const SizedBox.shrink(),
        bottom: BigButton(key: const Key('accountWaitCancel'), label: t('Cancel'), onTap: () => Navigator.pop(context)),
        children: [
          Padding(
            padding: EdgeInsets.symmetric(vertical: tight ? 12 : 26),
            child: Center(
              child: Stack(
                alignment: Alignment.center,
                children: [
                  SizedBox(
                    width: tight ? 80 : 110,
                    height: tight ? 80 : 110,
                    child: CircularProgressIndicator(strokeWidth: 4, color: Canopy.save.fill),
                  ),
                  _line(Icons.computer_outlined, size: tight ? 36 : 48, color: Canopy.accent),
                ],
              ),
            ),
          ),
        ],
      );
    }
    if (_step == _Step.denied) {
      return KitSheet(
        title: t('Your PC Said No'),
        head: const SizedBox.shrink(),
        bottom: Row(
          children: [
            Expanded(
              child: BigButton(label: t('Cancel'), twoLines: true, onTap: () => Navigator.pop(context)),
            ),
            const SizedBox(width: 10),
            Expanded(
              child: BigButton(
                key: const Key('accountTryAgain'),
                label: t('Try Again'),
                twoLines: true,
                job: Canopy.save,
                onTap: () => setState(() {
                  _step = _Step.code;
                  _typed.clear();
                }),
              ),
            ),
          ],
        ),
        children: const [],
      );
    }
    final code = readCode(_typed.text);
    return KitSheet(
      title: t('Scan the Code on Your PC'),
      bottom: BigButton(
        key: const Key('accountSignIn'),
        label: _busy ? t('Checking…') : t('Sign In'),
        icon: Icons.login_rounded,
        job: Canopy.save,
        // a code that just failed stays grey until it's changed
        onTap: code == null || _busy || (_note != null && code == _code) ? null : () => _try(code),
      ),
      children: [
        // the path under the title and Cancel, over the whole width (beside Cancel it broke mid-step)
        Text(
          pathWords(t('On your PC: Settings > Account > Sign In a Phone')),
          key: const Key('accountScanPath'),
          style: TextStyle(color: Canopy.muted, fontWeight: FontWeight.w700, fontSize: 14),
        ),
        if (widget.cameraStandIn != null)
          Center(
            child: SizedBox.square(dimension: small(context) ? 190 : 250, child: widget.cameraStandIn),
          )
        else if (widget.camera)
          ScanFrame(onDetect: _scanned),
        Text(
          t('Or type it'),
          style: TextStyle(color: Canopy.bright, fontWeight: FontWeight.w800, fontSize: 15),
        ),
        CodeBoxes(
          key: const Key('accountCode'),
          controller: _typed,
          length: 8,
          letters: true,
          onChanged: (_) => setState(() => _note = null),
          onDone: (v) {
            final c = readCode(v);
            if (c != null && c != _code) _try(c);
          },
        ),
        if (_note != null)
          Text(
            t(_note!),
            key: const Key('accountNote'),
            style: TextStyle(color: Canopy.warn, fontWeight: FontWeight.w800, fontSize: 14.5),
          ),
      ],
    );
  }
}

/// A code typed into boxes: 8 letters in 4 and 4, or 6 digits in 3 and 3. One field under them takes the typing.
class CodeBoxes extends StatefulWidget {
  const CodeBoxes({
    super.key,
    required this.controller,
    required this.length,
    this.letters = false,
    this.onChanged,
    this.onDone,
  });
  final TextEditingController controller;
  final int length;
  final bool letters;
  final ValueChanged<String>? onChanged, onDone;

  @override
  State<CodeBoxes> createState() => _CodeBoxesState();
}

class _CodeBoxesState extends State<CodeBoxes> {
  final _focus = FocusNode();

  @override
  void dispose() {
    _focus.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final text = widget.controller.text;
    final half = widget.length ~/ 2;
    final high = small(context) ? 46.0 : 56.0;
    Widget box(int i) {
      final here = _focus.hasFocus && i == text.length.clamp(0, widget.length - 1);
      return Expanded(
        child: Container(
          height: high,
          margin: const EdgeInsets.symmetric(horizontal: 2.5),
          alignment: Alignment.center,
          decoration: BoxDecoration(
            color: Canopy.field,
            borderRadius: BorderRadius.circular(12),
            border: Border.all(
              color: here ? Theme.of(context).colorScheme.primary : Canopy.fieldEdge,
              width: here ? 2.5 : 1.5,
            ),
          ),
          child: FittedBox(
            child: Text(
              i < text.length ? text[i] : '',
              style: TextStyle(color: Canopy.bright, fontWeight: FontWeight.w800, fontSize: high * 0.46),
            ),
          ),
        ),
      );
    }

    return Semantics(
      textField: true,
      label: widget.letters ? t('The code from your PC') : t('The code from your sign-in app'),
      value: text,
      child: GestureDetector(
        onTap: () => _focus.requestFocus(),
        child: Stack(
          children: [
            Row(
              children: [
                for (var i = 0; i < half; i++) box(i),
                const SizedBox(width: 12),
                for (var i = half; i < widget.length; i++) box(i),
              ],
            ),
            // the field that takes the typing, over the boxes, drawn clear
            Positioned.fill(
              child: Opacity(
                opacity: 0,
                child: TextField(
                  controller: widget.controller,
                  focusNode: _focus,
                  autocorrect: false,
                  enableSuggestions: false,
                  showCursor: false,
                  maxLength: widget.length,
                  keyboardType: widget.letters ? TextInputType.visiblePassword : TextInputType.number,
                  textCapitalization: TextCapitalization.characters,
                  inputFormatters: [
                    FilteringTextInputFormatter.allow(widget.letters ? RegExp('[A-Za-z0-9]') : RegExp('[0-9]')),
                    TextInputFormatter.withFunction((_, v) => v.copyWith(text: v.text.toUpperCase())),
                  ],
                  decoration: const InputDecoration(counterText: '', border: InputBorder.none),
                  onChanged: (v) {
                    setState(() {});
                    widget.onChanged?.call(v);
                    if (v.length == widget.length) widget.onDone?.call(v);
                  },
                ),
              ),
            ),
          ],
        ),
      ),
    );
  }
}

// The account ------------------------------------------------------------------------------------------------

class AccountPage extends StatefulWidget {
  const AccountPage({super.key});

  @override
  State<AccountPage> createState() => _AccountPageState();
}

class _AccountPageState extends State<AccountPage> {
  @override
  void initState() {
    super.initState();
    unawaited(account.refresh());
  }

  @override
  Widget build(BuildContext context) => ListenableBuilder(
    listenable: account,
    builder: (context, _) {
      final a = account;
      final tight = small(context);
      if (!a.signedIn) {
        // signed out while open (here or elsewhere): back to Me
        WidgetsBinding.instance.addPostFrameCallback((_) {
          if (context.mounted) Navigator.maybePop(context);
        });
        return const SizedBox.shrink();
      }
      final b = a.phoneBackup;
      final newest = a.pcBackups.firstOrNull;
      // Sign Out and Delete Account: pinned in thumb reach, but on a short screen at the end of the list, so they
      // never cover a row (spaceBetween still puts them at the foot when it all fits)
      // a short screen (any phone under 780 high: an iPhone SE is 667, not small()), where the list can reach it
      final short = tight || MediaQuery.sizeOf(context).height < 780;
      final foot = Column(
        mainAxisSize: MainAxisSize.min,
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          BigButton(
            key: const Key('accountSignOut'),
            label: t('Sign Out'),
            icon: Icons.logout_rounded,
            onTap: () => _signOut(context),
          ),
          if (a.deletingAt == 0)
            Center(
              child: TextButton(
                key: const Key('accountDelete'),
                onPressed: () => deleteAccount(context),
                child: Text(
                  t('Delete Account'),
                  style: TextStyle(color: Canopy.bad, fontWeight: FontWeight.w800, fontSize: 16),
                ),
              ),
            ),
        ],
      );
      return KitPage(
        title: t('Account'),
        bottom: short ? null : foot,
        child: EvenPage(
          children: [
            Column(
              children: [
                // deleting on a small phone: the note and every row before the picture
                if (!(a.deletingAt > 0 && tight)) ...[AccountPicture(size: tight ? 60 : 88), const SizedBox(height: 8)],
                Text(
                  a.name.isEmpty ? t('SprigCast Account') : a.name,
                  textAlign: TextAlign.center,
                  maxLines: 2,
                  overflow: TextOverflow.ellipsis,
                  style: TextStyle(fontWeight: FontWeight.w800, fontSize: tight ? 20 : 24, color: Canopy.bright),
                ),
              ],
            ),
            if (a.deletingAt > 0) const _Deleting(),
            ListCard(
              children: [
                KitRow(
                  key: const Key('accountPhoneBackup'),
                  leading: _line(Icons.smartphone_outlined),
                  title: t('Phone Backup'),
                  sub: a.backupFailed != null
                      ? t("Backup didn't work")
                      : b == null
                      ? t('Not backed up yet')
                      : whenWords(context, (b['made'] as num).toInt()),
                  subColor: a.backupFailed != null ? Canopy.warn : null,
                  onTap: () => openPage(context, const PhoneBackupPage()),
                ),
                KitRow(
                  key: const Key('accountPcBackups'),
                  leading: _line(Icons.computer_outlined),
                  title: t('PC Backups'),
                  sub: newest == null
                      ? t('None yet')
                      : '${gardenName(newest)} · ${whenWords(context, (newest['made'] as num).toInt())}',
                  onTap: () => openPage(context, const PcBackupsPage()),
                ),
                KitRow(
                  key: const Key('accountSecurity'),
                  leading: _line(Icons.shield_outlined),
                  title: t('Sign-In and Security'),
                  sub: a.twoStep ? t('Two-step is on') : t('Two-step is off'),
                  onTap: () => openPage(context, const SecurityPage()),
                ),
                KitRow(
                  key: const Key('accountDevices'),
                  leading: _line(Icons.devices_outlined),
                  title: t('Devices'),
                  sub: t('{0} signed in', [a.devices.length]),
                  onTap: () => openPage(context, const DevicesPage()),
                ),
                KitRow(
                  key: const Key('accountPrivacy'),
                  leading: _line(Icons.lock_outline_rounded),
                  title: t('Privacy and My Data'),
                  onTap: () => openPage(context, const PrivacyPage()),
                ),
              ],
            ),
            if (short)
              Padding(
                padding: EdgeInsets.only(top: tight ? 4 : 0),
                child: foot,
              ),
          ],
        ),
      );
    },
  );

  Future<void> _signOut(BuildContext context) async {
    final yes = await showKitSheet<bool>(
      context,
      (c) => KitSheet(
        title: t('Sign Out of Your Account?'),
        sub: onDevice(
          t('Your places, channel sign-ins and PC stay on this phone.'),
          ipad: t('Your places, channel sign-ins and PC stay on this iPad.'),
          tablet: t('Your places, channel sign-ins and PC stay on this tablet.'),
        ),
        bottom: BigButton(
          key: const Key('accountSignOutYes'),
          label: t('Sign Out'),
          icon: Icons.logout_rounded,
          job: Canopy.remove,
          onTap: () => Navigator.pop(c, true),
        ),
        children: const [],
      ),
    );
    if (yes == true) await account.signOut();
  }
}

// Phone Backup ----------------------------------------------------------------------------------------------

class PhoneBackupPage extends StatefulWidget {
  const PhoneBackupPage({super.key});

  @override
  State<PhoneBackupPage> createState() => _PhoneBackupPageState();
}

class _PhoneBackupPageState extends State<PhoneBackupPage> {
  bool _busy = false;
  String? _note;

  Future<void> _now() async {
    setState(() {
      _busy = true;
      _note = null;
    });
    final r = await account.backUp();
    if (!mounted) return;
    setState(() {
      _busy = false;
      _note = switch (r) {
        'ok' => null,
        'too_soon' => t('Backed up a moment ago. Try again in 10 minutes.'),
        'storage_full' => t("SprigCast's backups are full right now. Try again later."),
        'unreached' => t("Couldn't reach SprigCast. Check your connection."),
        _ => t("Backup didn't work. Try again soon."),
      };
    });
    if (r == 'ok') Buzz.lightImpact();
  }

  @override
  Widget build(BuildContext context) => ListenableBuilder(
    listenable: account,
    builder: (context, _) {
      final a = account;
      final b = a.phoneBackup;
      final tight = small(context);
      final failed = _note == null && a.backupFailed != null;
      return KitPage(
        title: t('Phone Backup'),
        child: EvenPage(
          spread: MainAxisAlignment.start,
          children: [
            Column(
              children: [
                _line(
                  failed ? Icons.cloud_upload_outlined : Icons.cloud_done_outlined,
                  size: tight ? 40 : 64,
                  color: failed ? Canopy.warn : Canopy.accent,
                ),
                Text(
                  b == null ? t('Not Backed Up Yet') : whenWords(context, (b['made'] as num).toInt()),
                  textAlign: TextAlign.center,
                  style: TextStyle(fontWeight: FontWeight.w800, fontSize: tight ? 21 : 27, color: Canopy.bright),
                ),
                Text(
                  _note ?? (failed ? t("Backup didn't work. Trying again soon.") : t('Last Backup')),
                  key: const Key('backupNote'),
                  textAlign: TextAlign.center,
                  style: TextStyle(
                    fontWeight: FontWeight.w800,
                    fontSize: 14.5,
                    color: _note != null || failed ? Canopy.warn : Canopy.muted,
                  ),
                ),
              ],
            ),
            BigButton(
              key: const Key('backupNow'),
              label: _busy ? t('Backing Up…') : t('Back Up Now'),
              icon: Icons.cloud_upload_outlined,
              job: Canopy.save,
              onTap: _busy ? null : _now,
            ),
            ListCard(
              children: [
                SwitchRow(
                  title: t('Back Up Automatically'),
                  sub: t('After a change, at most every 10 minutes'),
                  value: a.auto,
                  onChanged: (v) => a.setAuto(v),
                ),
                KitRow(
                  key: const Key('backupRestore'),
                  title: t('Restore'),
                  sub: b == null ? t('Nothing to bring back yet') : whenWords(context, (b['made'] as num).toInt()),
                  keepSub: true,
                  trailing: b == null
                      ? null
                      : SmallButton(
                          key: const Key('backupRestoreNow'),
                          label: t('Restore'),
                          onTap: () => bringBackSetup(context),
                        ),
                ),
              ],
            ),
            TwoLists(
              left: t('In the Backup'),
              leftItems: [t('Place Names'), t('Go Live Cards'), t('Titles'), t('Effects'), t('Language')],
              right: staysHere(),
              rightItems: [t('Channel Sign-Ins'), t('Stream Keys'), t('PC Pairing'), t('Photos and Videos')],
            ),
          ],
        ),
      );
    },
  );
}

/// "Bring Back Your Phone Setup?": what the backup holds, and the choice. Never brings it back by itself.
Future<void> bringBackSetup(BuildContext context) async {
  final keys = await account.fetchBackup();
  if (!context.mounted) return;
  if (keys == null) {
    ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(t("Couldn't get the backup. Try again soon."))));
    return;
  }
  final c = countSetup(keys);
  final yes = await showKitSheet<bool>(
    context,
    (s) => KitSheet(
      title: t('Bring Back Your Phone Setup?'),
      sub: [
        if (account.phoneBackup?['made'] is num)
          t('Saved {0}', [whenWords(context, (account.phoneBackup!['made'] as num).toInt())]),
        t('Sign in to each place again to go live.'),
      ].join('\n'),
      head: const SizedBox.shrink(),
      bottom: Row(
        children: [
          Expanded(
            child: BigButton(
              key: const Key('startFresh'),
              label: t('Start Fresh'),
              twoLines: true,
              onTap: () => Navigator.pop(s, false),
            ),
          ),
          const SizedBox(width: 10),
          Expanded(
            child: BigButton(
              key: const Key('bringBack'),
              label: t('Bring Back'),
              twoLines: true,
              job: Canopy.save,
              onTap: () => Navigator.pop(s, true),
            ),
          ),
        ],
      ),
      children: [
        ListCard(
          children: [
            KitRow(leading: _line(Icons.sensors_rounded), title: t('Places'), value: '${c.places}'),
            KitRow(leading: _line(Icons.image_outlined), title: t('Go Live Cards'), value: '${c.cards}'),
            KitRow(leading: _line(Icons.title_rounded), title: t('Titles'), value: '${c.titles}'),
            if (c.effects > 0)
              KitRow(
                leading: _line(Icons.face_retouching_natural_outlined),
                title: t('Effects'),
                trailing: _line(Icons.check_rounded, size: 22, color: Canopy.accent),
              ),
          ],
        ),
      ],
    ),
  );
  if (yes == true) {
    await account.bringBack(keys);
    if (context.mounted) {
      ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(t('Your phone setup is back.'))));
    }
  }
}

// PC Backups, Sign-In and Security (read-only: they change on the PC) -----------------------------------------

class PcBackupsPage extends StatelessWidget {
  const PcBackupsPage({super.key});

  @override
  Widget build(BuildContext context) {
    final list = account.pcBackups;
    return KitPage(
      title: t('PC Backups'),
      child: EvenPage(
        spread: MainAxisAlignment.start,
        children: [
          if (list.isEmpty)
            ListCard(
              children: [
                KitRow(
                  leading: _line(Icons.computer_outlined),
                  title: t('No PC backups yet'),
                  sub: t('Back up on your PC, in Settings > Account.'),
                  keepSub: true,
                ),
              ],
            )
          else
            ListCard(
              children: [
                for (final (i, b) in list.indexed)
                  KitRow(
                    leading: _line(Icons.computer_outlined),
                    title: gardenName(b),
                    titleLines: 2,
                    sub: [
                      whenWords(context, (b['made'] as num).toInt()),
                      if (b['blooms'] is num) t('{0} blooms', [b['blooms']]),
                    ].join(' · '),
                    keepSub: true,
                    value: i == 0 ? t('Newest') : null,
                  ),
              ],
            ),
          _note(t('Restore these on your PC, in Settings > Account.')),
        ],
      ),
    );
  }
}

Widget _note(String words) => Padding(
  padding: const EdgeInsets.symmetric(horizontal: 4),
  child: Text(
    words,
    style: TextStyle(color: Canopy.muted, fontWeight: FontWeight.w700, fontSize: 14),
  ),
);

class SecurityPage extends StatelessWidget {
  const SecurityPage({super.key});

  @override
  Widget build(BuildContext context) {
    final a = account;
    final left = (a.view?['recovery_codes_left'] as num?)?.toInt() ?? 0;
    return KitPage(
      title: t('Sign-In and Security'),
      child: EvenPage(
        spread: MainAxisAlignment.start,
        children: [
          ListCard(
            children: [
              KitRow(
                leading: _line(Icons.verified_user_outlined),
                title: t('Two-Step Sign-In'),
                value: a.twoStep ? t('On') : t('Off'),
              ),
              if (a.twoStep)
                KitRow(
                  leading: _line(Icons.password_rounded),
                  title: t('Recovery Codes'),
                  value: t('{0} left', [left]),
                ),
            ],
          ),
          Group(
            keep: true,
            label: t('Linked Sign-Ins'),
            child: ListCard(
              children: [
                for (final l in a.links)
                  KitRow(
                    leading: PlaceLogo('${l['place']}'),
                    title: '${l['name'] ?? ''}',
                    titleLines: 2,
                    sub: _placeName('${l['place']}'),
                    keepSub: true,
                  ),
                if (a.links.isEmpty) KitRow(title: t('None')),
              ],
            ),
          ),
          _note(t('Change these on your PC.')),
        ],
      ),
    );
  }

  static String _placeName(String p) => switch (p) {
    'twitch' => 'Twitch',
    'youtube' => 'YouTube',
    'kick' => 'Kick',
    'tiktok' => 'TikTok',
    'discord' => 'Discord',
    _ => p,
  };
}

// Devices -----------------------------------------------------------------------------------------------------

class DevicesPage extends StatelessWidget {
  const DevicesPage({super.key});

  @override
  Widget build(BuildContext context) => ListenableBuilder(
    listenable: account,
    builder: (context, _) {
      final list = [...account.devices]..sort((a, b) => (b['this'] == true ? 1 : 0) - (a['this'] == true ? 1 : 0));
      return KitPage(
        title: t('Devices'),
        bottom: BigButton(
          key: const Key('signOutEverywhere'),
          label: t('Sign Out Everywhere'),
          icon: Icons.logout_rounded,
          job: Canopy.remove,
          onTap: () => _everywhere(context),
        ),
        child: EvenPage(
          spread: MainAxisAlignment.start,
          children: [
            ListCard(
              children: [
                for (final d in list)
                  KitRow(
                    key: Key('device-${d['id']}'),
                    leading: _line(kindIcon('${d['kind']}')),
                    title: kindWords('${d['kind']}', here: d['this'] == true),
                    sub: d['this'] == true
                        ? t('Used now')
                        : d['last_used'] is num
                        ? usedWords(context, (d['last_used'] as num).toInt())
                        : null,
                    keepSub: true,
                    trailing: d['this'] == true
                        ? null
                        : SmallButton(
                            key: Key('deviceOut-${d['id']}'),
                            label: t('Sign Out'),
                            onTap: () => _one(context, d),
                          ),
                  ),
              ],
            ),
            _note(
              t(
                'A lost phone? Sign it out here. Its channel sign-ins and PC link are cleared the next time it goes online.',
              ),
            ),
          ],
        ),
      );
    },
  );

  Future<void> _one(BuildContext context, Map<String, dynamic> d) async {
    final yes = await _confirm(
      context,
      title: t('Sign It Out?'),
      sub: t(
        'It can’t open your account anymore. Its channel sign-ins and PC link are cleared the next time it goes online.',
      ),
      label: t('Sign It Out'),
      device: d,
    );
    if (yes == true && !await account.signOutDevice('${d['id']}') && context.mounted) {
      ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(t("Couldn't sign it out. Try again soon."))));
    }
  }

  Future<void> _everywhere(BuildContext context) async {
    final yes = await _confirm(
      context,
      title: t('Sign Out Everywhere?'),
      sub: t('Every device, this one too. Other phones also forget their channel sign-ins and PC.'),
      label: t('Sign Out Everywhere'),
    );
    if (yes == true && !await account.signOutEverywhere() && context.mounted) {
      ScaffoldMessenger.of(context)
          .showSnackBar(SnackBar(content: Text(t("Couldn't reach SprigCast. Check your connection."))));
    }
  }
}

Future<bool?> _confirm(
  BuildContext context, {
  required String title,
  required String sub,
  required String label,
  Map<String, dynamic>? device,
}) => showKitSheet<bool>(
  context,
  (c) => KitSheet(
    title: t(title), // (read again when drawn: the words follow a language change)
    sub: t(sub),
    head: const SizedBox.shrink(),
    bottom: Row(
      children: [
        Expanded(
          child: BigButton(label: t('Cancel'), twoLines: true, onTap: () => Navigator.pop(c, false)),
        ),
        const SizedBox(width: 10),
        Expanded(
          child: BigButton(
            key: const Key('confirmYes'),
            label: t(label),
            twoLines: true,
            job: Canopy.remove,
            onTap: () => Navigator.pop(c, true),
          ),
        ),
      ],
    ),
    children: [
      // which one: with two phones of the same kind, the day tells them apart
      if (device != null)
        ListCard(
          children: [
            KitRow(
              leading: _line(kindIcon('${device['kind']}')),
              title: kindWords('${device['kind']}'),
              sub: device['last_used'] is num ? usedWords(c, (device['last_used'] as num).toInt()) : null,
              keepSub: true,
            ),
          ],
        ),
    ],
  ),
);

// Privacy and My Data -------------------------------------------------------------------------------------------

class PrivacyPage extends StatefulWidget {
  const PrivacyPage({super.key});

  @override
  State<PrivacyPage> createState() => _PrivacyPageState();
}

class _PrivacyPageState extends State<PrivacyPage> {
  bool _busy = false;

  Future<void> _download(BuildContext from) async {
    final box = from.findRenderObject() as RenderBox?;
    setState(() => _busy = true);
    final text = await account.export();
    if (!mounted) return;
    setState(() => _busy = false);
    if (text == null) {
      ScaffoldMessenger.of(context)
          .showSnackBar(SnackBar(content: Text(t("Couldn't reach SprigCast. Check your connection."))));
      return;
    }
    try {
      final dir = await getTemporaryDirectory();
      final f = File('${dir.path}/sprigcast-account.json');
      await f.writeAsString(text);
      final r = await SharePlus.instance.share(
        ShareParams(
          files: [XFile(f.path, mimeType: 'application/json')],
          subject: t('My SprigCast account data'),
          sharePositionOrigin: box == null || !box.attached ? null : box.localToGlobal(Offset.zero) & box.size,
        ),
      );
      PhoneLog.add('account: my data shared (${r.status.name})');
    } catch (e) {
      PhoneLog.add('account: my data not shared: $e');
    }
  }

  @override
  Widget build(BuildContext context) => KitPage(
    title: t('Privacy and My Data'),
    child: EvenPage(
      spread: MainAxisAlignment.start,
      children: [
        TwoLists(
          left: t('Kept Online'),
          leftItems: [t('Name and Picture'), t('Linked Sign-Ins'), t('Phone and PC Backups'), t('Your Devices')],
          right: staysHere(),
          rightItems: [t('Stream Keys'), t('Channel Sign-Ins'), t('PC Pairing'), t('Photos and Videos')],
        ),
        ListCard(
          children: [
            Builder(
              builder: (b) => KitRow(
                key: const Key('myData'),
                leading: _line(Icons.download_outlined),
                title: t('My Data'),
                value: _busy ? t('Getting…') : t('Download'),
                onTap: _busy ? null : () => _download(b),
              ),
            ),
            KitRow(
              key: const Key('privacyPolicy'),
              leading: _line(Icons.policy_outlined),
              title: t('Privacy Policy'),
              value: t('Open'),
              onTap: () => launchUrl(privacyUrl, mode: LaunchMode.externalApplication),
            ),
          ],
        ),
      ],
    ),
  );
}

// Deleting ----------------------------------------------------------------------------------------------------

/// With two-step on: the 6-digit code (or a recovery code) deletes it now. Off: type DELETE, deleted in 24 hours.
Future<void> deleteAccount(BuildContext context) =>
    showKitSheet<void>(context, (_) => DeleteSheet(twoStep: account.twoStep));

class DeleteSheet extends StatefulWidget {
  const DeleteSheet({super.key, required this.twoStep});
  final bool twoStep;

  @override
  State<DeleteSheet> createState() => _DeleteSheetState();
}

class _DeleteSheetState extends State<DeleteSheet> {
  final _code = TextEditingController();
  final _typed = TextEditingController();
  bool _recovery = false, _busy = false;
  String? _note;

  @override
  void dispose() {
    _code.dispose();
    _typed.dispose();
    super.dispose();
  }

  bool get _ready => widget.twoStep
      ? (_recovery ? _typed.text.trim().length >= 8 : _code.text.length == 6)
      : _typed.text.trim() == 'DELETE';

  Future<void> _go() async {
    setState(() {
      _busy = true;
      _note = null;
    });
    final r = widget.twoStep
        ? await account.delete(code: _recovery ? _typed.text.trim() : _code.text)
        : await account.delete(typed: true);
    if (!mounted) return;
    if (r == 'deleted' || r == 'waiting') {
      Navigator.pop(context);
      return;
    }
    setState(() {
      _busy = false;
      _code.clear();
      _note = switch (r) {
        'wrong_code' || 'code_needed' => t("That code didn't work. Try the newest one."),
        'locked' || 'slow_down' => t('Too many tries. Wait a few minutes, then try again.'),
        'sign_in_again' => t('For this, sign in again with the code on your PC.'),
        'unreached' => t("Couldn't reach SprigCast. Check your connection."),
        _ => t("Couldn't delete it. Try again soon."),
      };
    });
  }

  @override
  Widget build(BuildContext context) {
    final two = widget.twoStep;
    return KitSheet(
      title: t('Delete Your Account?'),
      head: const SizedBox.shrink(),
      sub: two
          ? onDevice(
              t(
                'Your name, picture, linked sign-ins and every backup are deleted now. What’s on this phone and your PC stays.',
              ),
              ipad: t(
                'Your name, picture, linked sign-ins and every backup are deleted now. What’s on this iPad and your PC stays.',
              ),
              tablet: t(
                'Your name, picture, linked sign-ins and every backup are deleted now. What’s on this tablet and your PC stays.',
              ),
            )
          : onDevice(
              t(
                'Your name, picture, linked sign-ins and every backup are deleted in 24 hours. Until then, any signed-in device can cancel. What’s on this phone and your PC stays.',
              ),
              ipad: t(
                'Your name, picture, linked sign-ins and every backup are deleted in 24 hours. Until then, any signed-in device can cancel. What’s on this iPad and your PC stays.',
              ),
              tablet: t(
                'Your name, picture, linked sign-ins and every backup are deleted in 24 hours. Until then, any signed-in device can cancel. What’s on this tablet and your PC stays.',
              ),
            ),
      bottom: Row(
        children: [
          Expanded(
            child: BigButton(label: t('Cancel'), twoLines: true, onTap: () => Navigator.pop(context)),
          ),
          const SizedBox(width: 10),
          Expanded(
            child: BigButton(
              key: const Key('deleteYes'),
              label: _busy ? t('Deleting…') : t('Delete'),
              twoLines: true,
              job: Canopy.remove,
              onTap: _ready && !_busy ? _go : null,
            ),
          ),
        ],
      ),
      children: [
        if (two && !_recovery) ...[
          Text(
            t('Two-Step Code'),
            style: TextStyle(color: Canopy.bright, fontWeight: FontWeight.w800, fontSize: 15),
          ),
          CodeBoxes(
            key: const Key('deleteCode'),
            controller: _code,
            length: 6,
            onChanged: (_) => setState(() => _note = null),
          ),
          Align(
            alignment: Alignment.centerLeft,
            child: TextButton(
              key: const Key('useRecovery'),
              onPressed: () => setState(() => _recovery = true),
              child: Text(
                t('Use a Recovery Code'),
                style: TextStyle(color: Canopy.details, fontWeight: FontWeight.w800, fontSize: 15),
              ),
            ),
          ),
        ] else ...[
          Text(
            two ? t('Type a recovery code') : t('Type DELETE'),
            style: TextStyle(color: Canopy.text, fontWeight: FontWeight.w700, fontSize: 15),
          ),
          TextField(
            key: const Key('deleteTyped'),
            controller: _typed,
            autocorrect: false,
            enableSuggestions: false,
            textCapitalization: TextCapitalization.characters,
            onChanged: (_) => setState(() => _note = null),
            style: TextStyle(color: Canopy.bright, fontWeight: FontWeight.w800, fontSize: 18),
            decoration: InputDecoration(
              hintText: two ? 'XXXX-XXXX' : 'DELETE',
              filled: true,
              fillColor: Canopy.field,
              border: OutlineInputBorder(
                borderRadius: BorderRadius.circular(12),
                borderSide: BorderSide(color: Canopy.fieldEdge),
              ),
            ),
          ),
        ],
        if (_note != null)
          Text(
            _note!,
            key: const Key('deleteNote'),
            style: TextStyle(color: Canopy.warn, fontWeight: FontWeight.w800, fontSize: 14.5),
          ),
      ],
    );
  }
}

/// Deleted in 24 hours: when, and the way back.
class _Deleting extends StatefulWidget {
  const _Deleting();

  @override
  State<_Deleting> createState() => _DeletingState();
}

class _DeletingState extends State<_Deleting> {
  bool _busy = false;

  @override
  Widget build(BuildContext context) => ListCard(
    children: [
      Padding(
        padding: const EdgeInsets.fromLTRB(16, 12, 16, 12),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            Text(
              t('Deleted {0}', [whenWords(context, account.deletingAt)]),
              key: const Key('deletingWhen'),
              style: TextStyle(fontWeight: FontWeight.w800, fontSize: small(context) ? 17 : 19, color: Canopy.warn),
            ),
            Text(
              t('Nothing is deleted before then.'),
              style: TextStyle(fontWeight: FontWeight.w700, fontSize: 14.5, color: Canopy.muted),
            ),
            const SizedBox(height: 10),
            BigButton(
              key: const Key('keepAccount'),
              label: _busy ? t('Keeping…') : t('Keep My Account'),
              icon: Icons.undo_rounded,
              job: Canopy.save,
              onTap: _busy
                  ? null
                  : () async {
                      setState(() => _busy = true);
                      final ok = await account.keepAccount();
                      if (!context.mounted) return;
                      setState(() => _busy = false);
                      if (!ok) {
                        ScaffoldMessenger.of(
                          context,
                        ).showSnackBar(SnackBar(content: Text(t("Couldn't reach SprigCast. Check your connection."))));
                      }
                    },
            ),
          ],
        ),
      ),
    ],
  );
}

/// At the next open after a delete: once, then Me goes back to Optional.
Future<void> showDeletedNotice(BuildContext context) async {
  if (!account.loaded) await account.ready;
  if (!account.deletedNotice || !context.mounted) return;
  await showKitSheet<void>(
    context,
    (c) => KitSheet(
      title: t('Your Account Was Deleted'),
      sub: onDevice(
        t('What’s on this phone and your PC is still here.'),
        ipad: t('What’s on this iPad and your PC is still here.'),
        tablet: t('What’s on this tablet and your PC is still here.'),
      ),
      head: const SizedBox.shrink(),
      leading: Icon(Icons.check_circle_outline_rounded, size: 40, color: Canopy.accent),
      bottom: BigButton(label: t('OK'), onTap: () => Navigator.pop(c)),
      children: const [],
    ),
  );
  await account.noticeSeen();
}
