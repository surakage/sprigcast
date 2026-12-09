// The phone's own log: what the app did (connects, drops, camera and screen starts, errors), never chat text, keys,
// pairing codes, names or full addresses. It lives in two files of about 512 KB each (companion.log, then
// companion.1.log), so it never grows past about 1 MB.
//
// Pull it over USB: on Android it is in /sdcard/Android/data/com.slothbloom.sprigcast_companion/files/logs (adb pull),
// on iPhone in the app's Documents/logs. With "Send Logs to My PC" on (off until the streamer turns it on), new lines
// go to SprigCast every 30 s while connected, where they join the PC's own logs and reports. "Send Logs Now" sends the
// last lines once, plus the iPhone screen share's own log.
import 'dart:async';
import 'dart:io';

import 'package:flutter/foundation.dart';
import 'package:flutter/services.dart';
import 'package:path_provider/path_provider.dart';

class PhoneLog {
  PhoneLog._();

  static const fileBytes = 512 * 1024;
  static const keepLines = 500;

  /// The last lines, for sending and for tests.
  static final List<String> recent = [];

  /// Lines not yet sent to the PC (only gathered while sending is on).
  static final List<String> unsent = [];

  /// Off until the streamer turns it on in the menu.
  static final sendToPc = ValueNotifier<bool>(false);

  static Directory? folder;
  static IOSink? _sink;
  static int _bytes = 0;
  static final _iosScreen = MethodChannel('sprigcast/logs');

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
    }
    final sink = _sink;
    if (sink == null) return;
    sink.writeln(line);
    _bytes += line.length + 1;
    if (_bytes > fileBytes) _roll();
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

  /// The iPhone screen share's own log (written by the ScreenShare extension), "" when there is none.
  static Future<List<String>> screenShareLines() async {
    if (!Platform.isIOS) return const [];
    try {
      final text = await _iosScreen.invokeMethod<String>('read') ?? '';
      return [
        for (final line in text.split('\n'))
          if (line.trim().isNotEmpty) 'screen share: ${clean(line)}',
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

  /// While connected: send new lines every 30 s when the streamer turned sending on.
  void connected(bool on) {
    _connected = on;
    arm();
  }

  /// Starts or stops the 30 s sends (call after the menu switch changes).
  void arm() {
    _timer?.cancel();
    _timer = null;
    if (!_connected || !PhoneLog.sendToPc.value || !pcTakesLogs) return;
    sendNew();
    _timer = Timer.periodic(const Duration(seconds: 30), (_) => sendNew());
  }

  Future<void> sendNew() async {
    if (_busy || !PhoneLog.sendToPc.value || !pcTakesLogs) return;
    final taken = PhoneLog.unsent.length;
    final lines = [...PhoneLog.unsent, ...await PhoneLog.screenShareLines()];
    if (lines.isEmpty) return;
    _busy = true;
    try {
      await ask('phone.log', {'lines': lines});
      PhoneLog.unsent.removeRange(0, taken.clamp(0, PhoneLog.unsent.length));
      await PhoneLog.clearScreenShare();
    } catch (_) {
      // kept for the next try
    } finally {
      _busy = false;
    }
  }

  /// The menu's Send Logs Now: the last lines once, whether sending is on or not. Answers what to tell the streamer.
  Future<String> sendNow() async {
    if (!pcTakesLogs) return 'This SprigCast is too old to take phone logs. Update SprigCast first.';
    final lines = [...PhoneLog.recent, ...await PhoneLog.screenShareLines()];
    try {
      await ask('phone.log', {'lines': lines, 'all': true});
      PhoneLog.unsent.clear();
      return 'Sent ${lines.length} log lines to SprigCast.';
    } catch (e) {
      return "The logs didn't send: $e";
    }
  }

  void dispose() => _timer?.cancel();
}
