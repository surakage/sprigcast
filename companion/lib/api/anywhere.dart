// Control From Anywhere, the phone's side of the seal (user 2027-01-01, Honeysuckle's plan; spec and the PC's half:
// src/sprigcast/control/anywhere.py, relay: integrations/away-link). The phone reaches its PC through
// away.slothbloom.com when it isn't on the home network. The room only forwards, and every frame is sealed with a key
// only the phone and the PC hold, so the room can't read or replay them.
//
//   names    HKDF-SHA256(secret, salt "sprigcast-away-v1", info room | pc | phone | seal | alert)
//   hello    "SCA2" "H" dir | nonce (12 random) | sealed 16 random bytes        key: seal
//   data     "SCA2" "D" dir | counter (8, big end) | sealed text               key: HKDF(seal, "session"|pc|phone)
//            nonce = dir x4 | counter; the header is the cipher's extra data; dir P from the PC, F from the phone
//   alert    base64url(nonce 12 | sealed {"k","d","at"}), extra data "SCA2alert"  key: HKDF(secret, "alert")
//
// The secret comes from the PC on the home link (phone.anywhere) and lives only in the phone's secure storage. Nothing
// here logs the secret, a token, the room or what passes.
import 'dart:async';
import 'dart:convert';
import 'dart:math';
import 'dart:typed_data';

import 'package:crypto/crypto.dart' show Hmac, sha256;
import 'package:cryptography/cryptography.dart' show Chacha20, Mac, SecretBox, SecretKey;
import 'package:stream_channel/stream_channel.dart';
import 'package:web_socket_channel/web_socket_channel.dart';

const awaySalt = 'sprigcast-away-v1';
final _magic = ascii.encode('SCA2');
const fromPc = 0x50, fromPhone = 0x46; // P, F
const _hello = 0x48, _data = 0x44; // H, D
const _window = 64;
const mostFrame = 1048576;

/// HKDF-SHA256 (RFC 5869) with the relay's salt, the same names as the PC.
Uint8List hkdf(List<int> secret, String info, [int size = 32]) {
  final prk = Hmac(sha256, utf8.encode(awaySalt)).convert(secret).bytes;
  final out = <int>[];
  var block = <int>[];
  for (var i = 1; out.length < size; i++) {
    block = Hmac(sha256, prk).convert([...block, ...utf8.encode(info), i]).bytes;
    out.addAll(block);
  }
  return Uint8List.fromList(out.sublist(0, size));
}

Uint8List _hkdfBytes(List<int> secret, List<int> info) {
  final prk = Hmac(sha256, utf8.encode(awaySalt)).convert(secret).bytes;
  return Uint8List.fromList(Hmac(sha256, prk).convert([...info, 1]).bytes);
}

String _b64u(List<int> raw) => base64Url.encode(raw).replaceAll('=', '');

/// Everything one phone's link is made from its 32-byte secret.
class AwayNames {
  AwayNames(List<int> secret)
    : assert(secret.length == 32),
      room = hkdf(secret, 'room').map((b) => b.toRadixString(16).padLeft(2, '0')).join(),
      pcToken = _b64u(hkdf(secret, 'pc')),
      phoneToken = _b64u(hkdf(secret, 'phone')),
      sealKey = hkdf(secret, 'seal'),
      alertKey = hkdf(secret, 'alert');
  final String room, pcToken, phoneToken;
  final Uint8List sealKey, alertKey;

  /// The secret as phone.anywhere hands it over (base64url, padding optional); null when it isn't one.
  static Uint8List? secretFrom(String? text) {
    if (text == null || text.isEmpty) return null;
    try {
      final raw = base64Url.decode(text.padRight(text.length + (4 - text.length % 4) % 4, '='));
      return raw.length == 32 ? Uint8List.fromList(raw) : null;
    } catch (_) {
      return null;
    }
  }
}

final _aead = Chacha20.poly1305Aead();

Future<Uint8List> _seal(List<int> key, List<int> nonce, List<int> plain, List<int> aad) async {
  final box = await _aead.encrypt(plain, secretKey: SecretKey(key), nonce: nonce, aad: aad);
  return Uint8List.fromList([...box.cipherText, ...box.mac.bytes]);
}

Future<Uint8List?> _open(List<int> key, List<int> nonce, List<int> sealed, List<int> aad) async {
  if (sealed.length < 16) return null;
  try {
    final box = SecretBox(
      sealed.sublist(0, sealed.length - 16),
      nonce: nonce,
      mac: Mac(sealed.sublist(sealed.length - 16)),
    );
    return Uint8List.fromList(await _aead.decrypt(box, secretKey: SecretKey(key), aad: aad));
  } catch (_) {
    return null; // the wrong key, a changed byte
  }
}

final _random = Random.secure();
Uint8List randomBytes(int n) => Uint8List.fromList([for (var i = 0; i < n; i++) _random.nextInt(256)]);

/// This side's hello for a new connection: its fresh 16 random bytes, sealed with the seal key. [nonce] for tests.
Future<Uint8List> helloFrame(List<int> sealKey, int dir, List<int> mine, {List<int>? nonce}) async {
  final n = nonce ?? randomBytes(12);
  final head = [..._magic, _hello, dir, ...n];
  return Uint8List.fromList([...head, ...await _seal(sealKey, n, mine, head)]);
}

/// The other side's 16 random bytes, or null for a frame that isn't its hello.
Future<Uint8List?> openHello(List<int> sealKey, int dir, List<int> frame) async {
  if (frame.length != 4 + 2 + 12 + 16 + 16 || !_is(frame, _hello, dir)) return null;
  final got = await _open(sealKey, frame.sublist(6, 18), frame.sublist(18), frame.sublist(0, 18));
  return got != null && got.length == 16 ? got : null;
}

bool _is(List<int> frame, int kind, int dir) =>
    frame.length >= 6 &&
    frame[0] == 0x53 &&
    frame[1] == 0x43 &&
    frame[2] == 0x41 &&
    frame[3] == 0x32 &&
    frame[4] == kind &&
    frame[5] == dir;

/// One connection's own key, from both sides' hellos.
Uint8List sessionKey(List<int> sealKey, List<int> pcRandom, List<int> phoneRandom) =>
    _hkdfBytes(sealKey, [...utf8.encode('session'), ...pcRandom, ...phoneRandom]);

List<int> _counter(int c) {
  final b = ByteData(8)..setUint64(0, c);
  return b.buffer.asUint8List();
}

List<int> _nonce(int dir, int counter) => [dir, dir, dir, dir, ..._counter(counter)];

/// One data frame: [text] sealed with the session key, numbered [counter] (from 1).
Future<Uint8List> sealFrame(List<int> key, int dir, int counter, String text) async {
  final head = [..._magic, _data, dir, ..._counter(counter)];
  return Uint8List.fromList([...head, ...await _seal(key, _nonce(dir, counter), utf8.encode(text), head)]);
}

/// Opens the other side's data frames for one connection, refusing a counter already seen or far too old.
class FrameOpener {
  FrameOpener(this.key, this.dir);
  final List<int> key;
  final int dir;
  int highest = 0;
  final Set<int> _seen = {};

  Future<String?> open(List<int> frame) async {
    if (frame.length < 14 + 16 || frame.length > mostFrame || !_is(frame, _data, dir)) return null;
    final counter = ByteData.sublistView(Uint8List.fromList(frame.sublist(6, 14))).getUint64(0);
    if (counter < 1 || _seen.contains(counter) || counter <= highest - _window) return null;
    final plain = await _open(key, _nonce(dir, counter), frame.sublist(14), frame.sublist(0, 14));
    if (plain == null) return null;
    final String text;
    try {
      text = utf8.decode(plain);
    } catch (_) {
      return null;
    }
    _seen.add(counter);
    if (counter > highest) {
      highest = counter;
      _seen.removeWhere((c) => c <= highest - _window);
    }
    return text;
  }
}

/// An alert note from a notification: {"k": kind, "d": details, "at": seconds}, or null when it doesn't open.
Future<Map<String, dynamic>?> openAlert(List<int> alertKey, String note) async {
  try {
    final raw = base64Url.decode(note.padRight(note.length + (4 - note.length % 4) % 4, '='));
    if (raw.length <= 28) return null;
    final plain = await _open(alertKey, raw.sublist(0, 12), raw.sublist(12), ascii.encode('SCA2alert'));
    if (plain == null) return null;
    final v = jsonDecode(utf8.decode(plain));
    return v is Map<String, dynamic> ? v : null;
  } catch (_) {
    return null;
  }
}

/// What the room says about the PC: null not known yet, true its socket is in the room, false it isn't.
typedef PcHere = void Function(bool here);

/// The link to the PC through the relay room, as a WebSocketChannel of plain API text, so SprigCastClient runs the
/// same sign-in and asks over it as at home. [open] makes the room's socket (the phone token goes in a header, never
/// the URL). A second hello from the PC means it started over: this channel closes, and the client connects again.
class AwayChannel with StreamChannelMixin<dynamic> implements WebSocketChannel {
  AwayChannel(this.names, Uri room, {required WebSocketChannel Function(Uri, Map<String, String>) open, this.pcHere}) {
    _ws = open(room, {'Authorization': 'Bearer ${names.phoneToken}'});
    _ready = _ws.ready;
    _ready.catchError((Object e) => _end(null, '$e'));
    _sub = _ws.stream.listen(
      _received,
      onDone: () => _end(_ws.closeCode, _ws.closeReason),
      onError: (Object e) => _end(null, '$e'),
    );
  }

  final AwayNames names;
  final PcHere? pcHere;
  late final WebSocketChannel _ws;
  late final Future<void> _ready;
  late final StreamSubscription _sub;
  final _in = StreamController<dynamic>();
  final _mine = randomBytes(16);
  Uint8List? _session;
  List<int>? _theirs;
  FrameOpener? _opener;
  int _sent = 0;
  final List<String> _waiting = []; // what the client sent before the hellos crossed
  Future<void> _order = Future.value(); // frames are sealed and opened one after the other, in order
  int? _closeCode;
  String? _closeReason;
  bool _ended = false;
  bool _helloSent = false;

  /// The sealed stream is up (both hellos crossed).
  bool get sealed => _session != null && _helloSent;

  void _received(dynamic m) {
    if (m is String) {
      if (m == 'pong') return;
      try {
        final j = jsonDecode(m);
        if (j is Map && (j['t'] == 'hello' || j['t'] == 'pc')) {
          final here = j['t'] == 'hello' ? j['pc'] == true : j['on'] == true;
          pcHere?.call(here);
          if (here && !_helloSent) {
            // the phone's hello goes once the room says the PC is in it (the room drops frames for nobody, and the
            // PC sends its own hello when this phone joins or when it comes back)
            _helloSent = true;
            _order = _order.then((_) async {
              if (_ended) return;
              _ws.sink.add(await helloFrame(names.sealKey, fromPhone, _mine));
              await _flush();
            });
          } else if (!here && _helloSent) {
            // the PC left: the sealed stream went with it; it makes a fresh one when it's back
            if (_session != null) return _end(4405, 'pc left');
            _helloSent = false;
          }
        }
      } catch (_) {}
      return;
    }
    final frame = m is Uint8List ? m : Uint8List.fromList((m as List).cast<int>());
    _order = _order.then((_) => _frame(frame));
  }

  Future<void> _frame(Uint8List frame) async {
    if (_ended) return;
    if (frame.length > 4 && frame[4] == _hello) {
      final theirs = await openHello(names.sealKey, fromPc, frame);
      if (theirs == null) return;
      if (_session != null) {
        // the PC answers each phone hello with its hello again (the room's phone count may not go up on a
        // reconnect): the same random is the same connection; another random means the PC started over
        if (_listEq(theirs, _theirs)) return;
        return _end(4405, 'pc started over');
      }
      _theirs = theirs;
      _session = sessionKey(names.sealKey, theirs, _mine);
      _opener = FrameOpener(_session!, fromPc);
      return _flush();
    }
    final text = await _opener?.open(frame);
    if (text != null && !_ended) _in.add(text);
  }

  Future<void> _flush() async {
    final queued = [..._waiting];
    _waiting.clear();
    for (final t in queued) {
      await _sealOut(t);
    }
  }

  Future<void> _sealOut(String text) async {
    final key = _session;
    // (both hellos first: the PC opens nothing before it has the phone's)
    if (key == null || !_helloSent) return _waiting.add(text);
    _sent++;
    _ws.sink.add(await sealFrame(key, fromPhone, _sent, text));
  }

  void _send(String text) => _order = _order.then((_) => _ended ? null : _sealOut(text));

  /// A line for the room itself, not the PC ({"t": "push"}): plain text, which the room reads and never forwards.
  bool toRoom(String text) {
    if (_ended) return false;
    _ws.sink.add(text);
    return true;
  }

  void _end(int? code, String? reason) {
    if (_ended) return;
    _ended = true;
    _closeCode = code;
    _closeReason = reason;
    _sub.cancel();
    _ws.sink.close();
    _in.close();
  }

  @override
  Stream<dynamic> get stream => _in.stream;
  @override
  WebSocketSink get sink => _AwaySink(this);
  @override
  Future<void> get ready => _ready;
  @override
  int? get closeCode => _closeCode;
  @override
  String? get closeReason => _closeReason;
  @override
  String? get protocol => null;
}

class _AwaySink implements WebSocketSink {
  _AwaySink(this._c);
  final AwayChannel _c;
  @override
  void add(dynamic data) => _c._send('$data');
  @override
  void addError(Object error, [StackTrace? stackTrace]) {}
  @override
  Future addStream(Stream stream) => stream.forEach(add);
  @override
  Future close([int? closeCode, String? closeReason]) async => _c._end(closeCode ?? 1000, closeReason);
  @override
  Future get done => _c._in.done;
}

bool _listEq(List<int>? a, List<int>? b) {
  if (a == null || b == null || a.length != b.length) return false;
  for (var i = 0; i < a.length; i++) {
    if (a[i] != b[i]) return false;
  }
  return true;
}
