// SprigCast Companion: the streamer's phone app for SprigCast. Pair once on the home Wi-Fi, then Live (stream,
// record, blooms), Chat, Camera and Screen. No accounts and no outside servers: it only talks to your own PC.
import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:material_ui/material_ui.dart';

import 'api/client.dart';
import 'api/model.dart';
import 'api/pairing.dart';
import 'ui/home.dart';
import 'ui/pair_screen.dart';
import 'ui/theme.dart';

void main() => runApp(const CompanionApp());

class CompanionApp extends StatelessWidget {
  const CompanionApp({super.key, this.store});
  final PairingStore? store;

  @override
  Widget build(BuildContext context) => MaterialApp(
    title: 'SprigCast Companion',
    debugShowCheckedModeBanner: false,
    theme: Canopy.theme(),
    home: Root(store: store ?? SecurePairingStore()),
  );
}

/// Where the phone keeps its pairing: the PC's address and the phone's own key (Keystore / Keychain).
abstract class PairingStore {
  Future<Pairing?> load();
  Future<void> save(Pairing pairing);
  Future<void> forget();
}

class SecurePairingStore implements PairingStore {
  final _s = const FlutterSecureStorage();

  @override
  Future<Pairing?> load() async {
    final host = await _s.read(key: 'host');
    final key = await _s.read(key: 'key');
    if (host == null || key == null) return null;
    return Pairing(
      host: host,
      port: int.tryParse(await _s.read(key: 'port') ?? '') ?? defaultPort,
      key: key,
    );
  }

  @override
  Future<void> save(Pairing p) async {
    await _s.write(key: 'host', value: p.host);
    await _s.write(key: 'port', value: '${p.port}');
    await _s.write(key: 'key', value: p.key);
  }

  @override
  Future<void> forget() => _s.deleteAll();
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
    widget.store.load().then((saved) {
      if (saved != null) _start(saved.host, saved.port, key: saved.key);
      setState(() => loading = false);
    });
  }

  void _start(String host, int port, {String? key, String? code}) {
    model?.dispose();
    final client = SprigCastClient(
      host: host,
      port: port,
      key: key,
      code: code,
      events: CompanionModel.wanted,
      onKey: (k) => widget.store.save(Pairing(host: host, port: port, key: k)),
    );
    final next = CompanionModel(client);
    next.addListener(_watch);
    model = next;
    client.connect();
  }

  void _watch() {
    final m = model;
    if (m == null) return;
    if (m.link == Link.unpaired || m.link == Link.codeExpired) {
      problem = m.link == Link.codeExpired
          ? 'That code was wrong or ran out. Press Pair A Device again for a new one.'
          : 'This phone was removed in SprigCast. Pair it again.';
      if (m.link == Link.unpaired) widget.store.forget();
      m.removeListener(_watch);
      m.dispose();
      setState(() => model = null);
    }
  }

  @override
  Widget build(BuildContext context) {
    if (loading) return const Scaffold();
    final m = model;
    if (m == null) {
      return PairScreen(
        problem: problem,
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
