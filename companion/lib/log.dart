// The phone's own log: what the app did (connects, drops, camera and screen starts, errors), never chat text, keys,
// pairing codes, names or full addresses. It lives in two files of about 512 KB each (companion.log, then
// companion.1.log), so it never grows past about 1 MB.
//
// Pull it over USB: on Android it is in /sdcard/Android/data/com.slothbloom.sprigcast_companion/files/logs (adb pull),
// on iPhone in the app's Documents/logs. With "Save Logs On My PC Too" on (off until the streamer turns it on), new lines
// go to SprigCast every 30 s while connected, where they join the PC's own logs and reports. "Send Logs Now" sends the
// last lines once, plus the iPhone screen share's own log.
import 'dart:async';
import 'dart:convert';
import 'dart:io';

import 'package:flutter/foundation.dart';
import 'package:flutter/services.dart';
import 'package:path_provider/path_provider.dart';

import 'i18n.dart';

class PhoneLog {
  PhoneLog._();

  static const fileBytes = 512 * 1024;
  static const keepLines = 500;

  /// The last lines, for the PC and for tests. Send Logs and Share take [all].
  static final List<String> recent = [];

  /// Lines not yet sent to the PC (only gathered while sending is on).
  static final List<String> unsent = [];

  /// Off until the streamer turns it on in the menu.
  static final sendToPc = ValueNotifier<bool>(false);

  /// True while the app is out of sight (another app or the lock screen is in front); sends wait for its return.
  static final away = ValueNotifier<bool>(false);

  /// Told when a line joins [unsent], so the sender wakes only when there is something to send.
  static void Function()? onNew;

  static Directory? folder;
  static IOSink? _sink;
  static int _bytes = 0;
  static final _iosScreen = MethodChannel('sprigcast/logs');

  /// Android's own lines (AppLog.kt): encoders, links, Go Live, sharing.
  static final _appLog = MethodChannel('sprigcast/appLog');

  /// Opens the log file and catches every error the app doesn't. Safe to call twice.
  static Future<void> start() async {
    if (folder != null) return;
    final original = debugPrint;
    debugPrint = (String? message, {int? wrapWidth}) {
      if (message != null) add(message);
      original(message, wrapWidth: wrapWidth);
    };
    final flutterError = FlutterError.onError;
    FlutterError.onError = (details) {
      add('error: ${details.exceptionAsString()}\n${details.stack ?? ''}'.trimRight());
      flutterError?.call(details);
    };
    PlatformDispatcher.instance.onError = (error, stack) {
      add('error: $error\n$stack'.trimRight());
      return false;
    };
    if (!kIsWeb && Platform.isAndroid) {
      _appLog.setMethodCallHandler((call) async {
        if (call.method == 'line') add('android ${call.arguments}');
        return null;
      });
    }
    try {
      final base = Platform.isAndroid ? await getExternalStorageDirectory() : await getApplicationDocumentsDirectory();
      if (base == null) return;
      final dir = Directory('${base.path}/logs');
      await dir.create(recursive: true);
      folder = dir;
      final file = File('${dir.path}/companion.log');
      _bytes = await file.exists() ? await file.length() : 0;
      _sink = file.openWrite(mode: FileMode.append);
      final send = File('${dir.path}/send');
      sendToPc.value = await send.exists() && (await send.readAsString()).trim() == 'on';
    } catch (e) {
      folder = null; // tests and desktops: memory only
    }
    sendToPc.addListener(_keepSend);
    // out of sight is where an app gets closed: what's written goes to the file now
    away.addListener(() {
      if (away.value) _flush();
    });
    add('app started: ${Platform.operatingSystem} ${Platform.operatingSystemVersion}');
  }

  static void _keepSend() {
    final dir = folder;
    if (!sendToPc.value) unsent.clear();
    if (dir == null) return;
    File('${dir.path}/send').writeAsString(sendToPc.value ? 'on' : 'off').then((_) {}, onError: (_) {});
  }

  /// Adds one line (with the time). Addresses are cut to their last number.
  static void add(String text) {
    final line = '${_time(DateTime.now())} ${clean(text)}';
    recent.add(line);
    if (recent.length > keepLines) recent.removeRange(0, recent.length - keepLines);
    if (sendToPc.value) {
      unsent.add(line);
      if (unsent.length > keepLines) unsent.removeRange(0, unsent.length - keepLines);
      onNew?.call();
    }
    final sink = _sink;
    if (sink == null) return;
    // an IOSink takes no writes while it flushes (Dew, trial 2679: "StreamSink is bound to a stream"): hold them
    if (_flushing) {
      _held.add(line);
    } else {
      sink.writeln(line);
    }
    _bytes += line.length + 1;
    if (_bytes > fileBytes && !_flushing) return _roll();
    // to the file within a second, not when the buffer fills: an app closed from the switcher lost its last
    // minutes (Dew's run C, 2027-01-01: 12:47 to 12:50 gone, the only record of that fault)
    _flushSoon ??= Timer(const Duration(seconds: 1), _flush);
  }

  static Timer? _flushSoon;
  static bool _flushing = false;
  static final List<String> _held = [];

  static Future<void> _flush() async {
    _flushSoon = null;
    final sink = _sink;
    if (sink == null || _flushing) return;
    _flushing = true;
    try {
      await sink.flush();
    } catch (_) {
    } finally {
      _flushing = false;
      if (_held.isNotEmpty) {
        final now = _sink;
        if (now != null) {
          for (final l in _held) {
            now.writeln(l);
          }
          _flushSoon ??= Timer(const Duration(seconds: 1), _flush);
        }
        _held.clear();
      }
    }
  }

  static void _roll() {
    final dir = folder!;
    final old = _sink;
    _sink = null;
    _bytes = 0;
    old?.close().then((_) async {
      try {
        await File('${dir.path}/companion.log').rename('${dir.path}/companion.1.log');
      } catch (_) {}
      _sink = File('${dir.path}/companion.log').openWrite(mode: FileMode.append);
    });
  }

  /// "192.168.1.20" becomes "x.x.x.20", so a log never carries a whole address.
  static String clean(String text) =>
      text.replaceAllMapped(RegExp(r'\b\d{1,3}\.\d{1,3}\.\d{1,3}\.(\d{1,3})\b'), (m) => 'x.x.x.${m[1]}');

  static String _time(DateTime t) {
    String two(int n) => n.toString().padLeft(2, '0');
    final ms = t.millisecond.toString().padLeft(3, '0');
    return '${t.year}-${two(t.month)}-${two(t.day)} ${two(t.hour)}:${two(t.minute)}:${two(t.second)}.$ms';
  }

  /// Everything kept: the two files, then the newest lines from memory (the file may not have them yet). The 500 lines
  /// in memory were only the last half hour of a 4-hour stream (tester logs 2026-12-20 and 21).
  static Future<List<String>> all() async {
    final newest = [for (final line in recent) ...line.split('\n')];
    final dir = folder;
    if (dir == null) return newest;
    final kept = <String>[];
    for (final name in const ['companion.1.log', 'companion.log']) {
      try {
        final bytes = await File('${dir.path}/$name').readAsBytes();
        kept.addAll(const LineSplitter().convert(utf8.decode(bytes, allowMalformed: true)));
      } catch (_) {} // not there yet, or being rolled over
    }
    if (newest.isEmpty) return kept;
    final overlap = kept.indexOf(newest.first);
    return [...overlap < 0 ? kept : kept.take(overlap), ...newest];
  }

  /// The iPhone screen share's own log (written by the ScreenShare extension), "" when there is none.
  /// Away from the PC (user 2026-12-12: "wont allow me to send logs if I am away from my computer"): the logs as
  /// one text file for the phone's own Share sheet (email, Discord, Drive). Same lines the PC would get: never chat
  /// text, names or keys.
  static Future<File> shareFile(String label) async {
    final lines = [...await all(), ...await screenShareLines()];
    final dir = await getTemporaryDirectory();
    final stamp = DateTime.now().toIso8601String().substring(0, 16).replaceAll(':', '-');
    final file = File('${dir.path}/sprigcast-companion-log-$stamp.txt');
    await file.writeAsString(['SprigCast Companion $label', ...lines].join('\n'));
    return file;
  }

  static Future<List<String>> screenShareLines() async {
    if (!Platform.isIOS) return const [];
    try {
      final text = await _iosScreen.invokeMethod<String>('read') ?? '';
      return [
        for (final line in text.split('\n'))
          if (line.trim().isNotEmpty)
            line.trimLeft().startsWith('screen share:') ? clean(line.trimLeft()) : 'screen share: ${clean(line)}',
      ];
    } on MissingPluginException {
      return const [];
    } catch (e) {
      return ['screen share log not read: $e'];
    }
  }

  static Future<void> clearScreenShare() async {
    if (!Platform.isIOS) return;
    try {
      await _iosScreen.invokeMethod('clear');
    } catch (_) {}
  }
}

/// Sends the log to SprigCast with `phone.log {lines}`. Only does anything when SprigCast lists the "phone.log"
/// feature (older PCs don't take phone logs).
class LogSender {
  LogSender(this.ask, this.features);

  final Future<Map<String, dynamic>> Function(String action, [Map<String, dynamic> data]) ask;
  final Set<String> Function() features;
  Timer? _timer;
  bool _busy = false;
  bool _connected = false;

  bool get pcTakesLogs => features().contains('phone.log');

  /// While connected and sending is on: new lines go to the PC in one batch up to 30 s after the first of them,
  /// and only while the app is in sight. Nothing runs while nothing new is logged.
  void connected(bool on) {
    _connected = on;
    arm();
  }

  /// Starts or stops sending (call after the menu switch changes).
  void arm() {
    _timer?.cancel();
    _timer = null;
    PhoneLog.away.removeListener(_awayChanged);
    if (PhoneLog.onNew == _soon) PhoneLog.onNew = null;
    if (!_on) return;
    PhoneLog.onNew = _soon;
    PhoneLog.away.addListener(_awayChanged);
    if (!PhoneLog.away.value) sendNew();
  }

  bool get _on => _connected && PhoneLog.sendToPc.value && pcTakesLogs;

  /// A line arrived: send within 30 s, unless a send is already waiting or the app is out of sight.
  void _soon() {
    if (_timer?.isActive == true || PhoneLog.away.value || !_on) return;
    _timer = Timer(const Duration(seconds: 30), sendNew);
  }

  /// Back in sight: send what gathered while away (the iPhone screen share writes its log then); out of sight: wait.
  void _awayChanged() {
    if (PhoneLog.away.value) {
      _timer?.cancel();
      _timer = null;
    } else if (_on) {
      sendNew();
    }
  }

  Future<void> sendNew() async {
    if (_busy || !PhoneLog.sendToPc.value || !pcTakesLogs) return;
    final taken = PhoneLog.unsent.length;
    final lines = [...PhoneLog.unsent, ...await PhoneLog.screenShareLines()];
    if (lines.isEmpty) return;
    _busy = true;
    try {
      for (final piece in logPieces(lines)) {
        await ask('phone.log', {'lines': piece});
      }
      PhoneLog.unsent.removeRange(0, taken.clamp(0, PhoneLog.unsent.length));
      await PhoneLog.clearScreenShare();
    } catch (_) {
      // kept for the next try
    } finally {
      _busy = false;
    }
    // lines that came in during the send, or a failed send, go with the next batch
    if (PhoneLog.unsent.isNotEmpty && _on) _soon();
  }

  /// The menu's Send Logs Now: the last lines once, whether sending is on or not. Answers whether it went and what
  /// to tell the streamer. Gives up after [wait] when the PC doesn't answer.
  /// The phone also writes its own line about it ("logs sent to the PC (N lines)" / "logs not sent: why"), so the
  /// phone's log shows a send happened, not only the PC's.
  Future<({bool ok, String words})> sendNow({Duration wait = const Duration(seconds: 10)}) async {
    final r = await _sendNow(wait);
    PhoneLog.add(
      r.ok ? 'logs sent to the PC (${r.lines} ${r.lines == 1 ? 'line' : 'lines'})' : 'logs not sent: ${r.why}',
    );
    return (ok: r.ok, words: r.words);
  }

  Future<({bool ok, String words, int lines, String why})> _sendNow(Duration wait) async {
    if (!pcTakesLogs) {
      return (
        ok: false,
        words: t("Couldn't Send: This SprigCast Is Too Old for Phone Logs. Update SprigCast First."),
        lines: 0,
        why: 'this SprigCast is too old for phone logs',
      );
    }
    final lines = [...PhoneLog.recent, ...await PhoneLog.screenShareLines()];
    try {
      // the PC takes at most 500 lines a call (iPhone: the app's lines plus the screen share's log went over)
      var first = true;
      for (final piece in lines.isEmpty ? [<String>[]] : logPieces(lines)) {
        await ask('phone.log', {'lines': piece, if (first) 'all': true}).timeout(wait);
        first = false;
      }
      PhoneLog.unsent.clear();
      await PhoneLog.clearScreenShare();
      return (
        ok: true,
        words: lines.length == 1
            ? t('Logs Sent to Your PC (1 Line)')
            : t('Logs Sent to Your PC ({0} Lines)', [lines.length]),
        lines: lines.length,
        why: '',
      );
    } on TimeoutException {
      return (
        ok: false,
        words: t("Couldn't Send: Your PC Didn't Answer. Check SprigCast Is Open."),
        lines: 0,
        why: "the PC didn't answer in ${wait.inSeconds} s",
      );
    } catch (e) {
      return (ok: false, words: t("Couldn't Send: {0}", [e]), lines: 0, why: '$e');
    }
  }

  void dispose() {
    _connected = false;
    arm();
  }
}

/// The PC's phone.log takes at most this many lines a call.
const logPieceMax = 500;

/// [lines] cut into pieces of at most [logPieceMax], in order.
List<List<String>> logPieces(List<String> lines) => [
  for (var i = 0; i < lines.length; i += logPieceMax)
    lines.sublist(i, i + logPieceMax > lines.length ? lines.length : i + logPieceMax),
];
