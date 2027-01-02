// Get Ready: once, right after pairing (user 2027-01-01, the hand-off test: "make it easier to do that process next
// time"). The two things a phone needs before going live away from home: Control From Anywhere (switched on at the
// PC, so this shows its state and where) and the stream keys from the PC (it asks there first).
import 'package:material_ui/material_ui.dart';

import '../api/client.dart' show ApiError, Link;
import '../api/model.dart';
import '../golive/phone_live.dart';
import '../golive/setup.dart' show KeysFromPc, offerKeysFromPc;
import '../i18n.dart';
import 'anywhere_ui.dart' show anywhereBlue;
import 'kit.dart';
import 'theme.dart';

/// Whether a phone just paired should see Get Ready: there's something to do on it.
bool getReadyHelps(CompanionModel m) => !m.anywhereOn || offerKeysFromPc(m);

class GetReadyPage extends StatefulWidget {
  const GetReadyPage({super.key, required this.model});
  final CompanionModel model;

  @override
  State<GetReadyPage> createState() => _GetReadyPageState();
}

class _GetReadyPageState extends State<GetReadyPage> {
  CompanionModel get model => widget.model;
  bool get _canAsk => canAskAnywhere(model);

  /// The PC can send keys here (home link), whether or not some are in already.
  bool get _keysHere =>
      GoSetup.supported &&
      model.link == Link.connected &&
      !model.viaAnywhere &&
      model.features.contains('phone.streamKeys');

  @override
  Widget build(BuildContext context) => KitPage(
    title: t('Get Ready'),
    child: ListenableBuilder(
      listenable: Listenable.merge([model, goSetup]),
      builder: (context, _) {
        final keys = [
          for (final p in goPlaces)
            if (goSetup.keys.containsKey(p.id)) p.name,
        ];
        return EvenPage(
          spread: MainAxisAlignment.start,
          bottom: BigButton(
            key: const Key('getReadyDone'),
            label: t('Done'),
            job: Canopy.save,
            onTap: () => Navigator.pop(context),
          ),
          children: [
            ListCard(
              children: [
                KitRow(
                  key: const Key('readyAnywhere'),
                  leading: Icon(Icons.public_rounded, color: anywhereBlue),
                  title: t('Control From Anywhere'),
                  sub: model.anywhereOn || _canAsk ? null : t('Turn it on in SprigCast: Tools > Phone & Guests'),
                  keepSub: true,
                  trailing: AnywhereState(model: model, buttonKey: const Key('readyAnywhereOn')),
                ),
                if (GoSetup.supported)
                  KitRow(
                    key: const Key('readyKeys'),
                    leading: Icon(Icons.key_rounded, color: Canopy.text),
                    title: t('Stream Keys'),
                    sub: keys.isEmpty ? t('None on this phone yet') : keys.join(', '),
                    keepSub: true,
                    // keys in: a quiet Get Again here, so Done is the one clear button (Petal)
                    trailing: keys.isNotEmpty && _keysHere
                        ? KeysFromPc(
                            key: const Key('readyKeysAgain'),
                            setup: goSetup,
                            again: true,
                            quiet: true,
                            ask: () => model.client.ask('phone.streamKeys'),
                          )
                        : null,
                  ),
              ],
            ),
            if (keys.isEmpty && offerKeysFromPc(model))
              KeysFromPc(
                key: const Key('readyKeysFromPc'),
                setup: goSetup,
                quiet: true,
                ask: () => model.client.ask('phone.streamKeys'),
              ),
          ],
        );
      },
    ),
  );
}

/// At home with a PC that can ask (PR 3228 rides on phone.anywhere): Turn On; otherwise where it is on the PC.
bool canAskAnywhere(CompanionModel m) =>
    !m.anywhereOn && m.link == Link.connected && !m.viaAnywhere && m.features.contains('phone.anywhere');

/// Control From Anywhere's state at a row's end: a Turn On that asks the PC (it shows its own Allow), or a plain
/// On / Off the PC sets.
class AnywhereState extends StatefulWidget {
  const AnywhereState({super.key, required this.model, this.buttonKey});
  final CompanionModel model;
  final Key? buttonKey;

  @override
  State<AnywhereState> createState() => _AnywhereStateState();
}

class _AnywhereStateState extends State<AnywhereState> {
  bool asking = false;

  Future<void> _turnOn() async {
    setState(() => asking = true);
    String? said;
    try {
      await widget.model.askAnywhereOn();
    } on ApiError catch (e) {
      said = e.code == 'declined' ? t('Not Sent') : e.message;
    } catch (e) {
      said = '$e';
    }
    if (!mounted) return;
    setState(() => asking = false);
    if (said != null) ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(said)));
  }

  @override
  Widget build(BuildContext context) {
    final m = widget.model;
    if (canAskAnywhere(m)) {
      return SmallButton(
        key: widget.buttonKey,
        label: asking ? t('Answer on Your PC') : t('Turn On'),
        job: Canopy.save,
        onTap: asking ? null : _turnOn,
      );
    }
    return Text(
      m.anywhereOn ? t('On') : t('Off'),
      style: TextStyle(fontWeight: FontWeight.w800, fontSize: 14.5, color: m.anywhereOn ? anywhereBlue : Canopy.muted),
    );
  }
}
