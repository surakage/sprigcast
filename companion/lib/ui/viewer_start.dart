// The app's first question, I Stream or I Watch, and a viewer's sign-in (Petal's critter-viewer boards, approved by the
// user 2026-12-25). The answer only picks which screens come first: a stream's controls still need its PC linked.
import 'package:material_ui/material_ui.dart';

import '../golive/sign_in.dart' show SignInProblem;
import '../i18n.dart';
import '../viewer/guide.dart';
import '../viewer/viewer.dart';
import 'critters_page.dart' show CritterArt, quietWords, strongWords;
import 'kit.dart';
import 'theme.dart';

/// A big card that opens a side of the app.
class SideCard extends StatelessWidget {
  const SideCard({
    super.key,
    required this.icon,
    required this.title,
    this.text,
    required this.note,
    this.picked,
    required this.onTap,
  });
  final IconData icon;
  final String title, note;
  final String? text;

  /// In the Switch sheet: whether it's the side on now. Null: a "›" instead of the dot.
  final bool? picked;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) {
    final tight = small(context);
    return Semantics(
      button: true,
      selected: picked,
      child: Material(
        color: Canopy.card,
        shape: RoundedRectangleBorder(
          borderRadius: BorderRadius.circular(14),
          side: BorderSide(
            color: picked == true ? Canopy.pickRing : Canopy.buttonEdge,
            width: picked == true ? 2.5 : 1,
          ),
        ),
        child: InkWell(
          borderRadius: BorderRadius.circular(14),
          onTap: onTap,
          child: Padding(
            padding: EdgeInsets.symmetric(horizontal: 14, vertical: tight ? 11 : 16),
            child: Row(
              children: [
                KitTile(icon, Canopy.save.fill, size: tight ? 42 : 50),
                const SizedBox(width: 14),
                Expanded(
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Text(title, style: strongWords(tight ? 17 : 19)),
                      if (text != null) Text(text!, style: quietWords(14).copyWith(color: Canopy.text)),
                      Text(note, style: quietWords()),
                    ],
                  ),
                ),
                const SizedBox(width: 8),
                if (picked case final on?)
                  RadioDot(on: on)
                else
                  Icon(Icons.chevron_right_rounded, color: Canopy.muted, size: 26),
              ],
            ),
          ),
        ),
      ),
    );
  }
}

class WelcomePage extends StatelessWidget {
  const WelcomePage({super.key, required this.onStream, required this.onWatch});
  final VoidCallback onStream, onWatch;

  @override
  Widget build(BuildContext context) {
    final tight = small(context);
    final room = MediaQuery.sizeOf(context).height;
    return Scaffold(
      body: SafeArea(
        child: EvenPage(
          spread: MainAxisAlignment.spaceEvenly,
          bottom: Text(
            t('Do both? Pick either one now and add the other from Me.'),
            textAlign: TextAlign.center,
            style: quietWords(),
          ),
          children: [
            Image.asset('assets/pip/hello.png', height: (room * (room >= 800 ? 0.3 : 0.24)).clamp(72, 300)),
            Column(
              children: [
                Text(t('Welcome To SprigCast'), textAlign: TextAlign.center, style: strongWords(tight ? 23 : 28)),
                const SizedBox(height: 4),
                Text(t('Pick one. You can switch any time.'), textAlign: TextAlign.center, style: quietWords(15.5)),
              ],
            ),
            SideCard(
              key: const Key('iStream'),
              icon: Icons.sensors_rounded,
              title: t('I Stream'),
              text: t('Control my stream from here'),
              note: t('Links to SprigCast on your PC'),
              onTap: onStream,
            ),
            SideCard(
              key: const Key('iWatch'),
              icon: Icons.pets_rounded,
              title: t('I Watch'),
              text: t('Raise my partner and catch critters'),
              note: t('Sign in with Twitch or Kick'),
              onTap: onWatch,
            ),
          ],
        ),
      ),
    );
  }
}

/// I Watch, not signed in: the account they chat with.
class ViewerSignIn extends StatefulWidget {
  const ViewerSignIn({super.key, required this.viewer, required this.onBack});
  final Viewer viewer;
  final VoidCallback onBack;

  @override
  State<ViewerSignIn> createState() => _ViewerSignInState();
}

class _ViewerSignInState extends State<ViewerSignIn> {
  String? _going, _said;

  @override
  void dispose() {
    if (_going != null) widget.viewer.cancelSignIn();
    super.dispose();
  }

  Future<void> _tap(String place) async {
    if (_going != null) return widget.viewer.cancelSignIn();
    setState(() {
      _going = place;
      _said = null;
    });
    String? said;
    try {
      await widget.viewer.signIn(place);
    } on SignInProblem catch (e) {
      said = e.message;
    }
    if (mounted) {
      setState(() {
        _going = null;
        _said = said;
      });
    }
  }

  @override
  Widget build(BuildContext context) {
    final tight = small(context);
    return PopScope(
      canPop: false,
      onPopInvokedWithResult: (popped, _) {
        if (!popped) widget.onBack();
      },
      child: Scaffold(
        body: SafeArea(
          child: Column(
            children: [
              Container(
                constraints: headHigh(context),
                padding: const EdgeInsets.only(left: 6, right: 14),
                decoration: BoxDecoration(
                  border: Border(bottom: BorderSide(color: Canopy.edge)),
                ),
                child: Row(
                  children: [
                    IconButton(
                      key: const Key('watchBack'),
                      tooltip: MaterialLocalizations.of(context).backButtonTooltip,
                      icon: Icon(Icons.arrow_back_rounded, color: Canopy.bright),
                      onPressed: widget.onBack,
                    ),
                    Expanded(child: OneLine(t('I Watch'), style: strongWords(tight ? 21 : 25))),
                  ],
                ),
              ),
              Expanded(
                child: LayoutBuilder(
                  builder: (context, box) {
                    // the sign-in rows and Try A Demo always show without scrolling: the picture gives way first, then
                    // the notes on the smallest screens (a flip phone's cover)
                    final cover = box.maxHeight < 440;
                    final art = cover ? 0.0 : (box.maxHeight - (tight ? 430 : 480)).clamp(0.0, 260.0);
                    return EvenPage(
                      spread: MainAxisAlignment.spaceEvenly,
                      bottom: cover
                          ? null
                          : Text(
                              '${t('SprigCast only reads your name. It never posts for you.')}\n'
                              '${t('No stream controls here, and no list of other viewers.')}',
                              textAlign: TextAlign.center,
                              style: quietWords(),
                            ),
                      children: [
                        if (art >= 64) CritterArt(critterGuide, 1, art),
                        Column(
                          children: [
                            Text(
                              t('Sign In To See Your Critters'),
                              textAlign: TextAlign.center,
                              style: strongWords(tight ? 20 : 24),
                            ),
                            if (!cover) ...[
                              const SizedBox(height: 6),
                              Text(
                                t('Use the account you chat with. Your partner and catches follow that name.'),
                                textAlign: TextAlign.center,
                                style: quietWords(15),
                              ),
                            ],
                          ],
                        ),
                        if (_said != null)
                          Text(
                            _said!,
                            textAlign: TextAlign.center,
                            style: quietWords(15).copyWith(color: Canopy.warn),
                          ),
                        Column(
                          mainAxisSize: MainAxisSize.min,
                          children: [
                            Group(
                              label: t('Sign In With'),
                              keep: true,
                              child: ListCard(
                                children: [
                                  for (final (id, name) in viewerPlaces)
                                    KitRow(
                                      key: Key('watch-$id'),
                                      leading: PlaceLogo(id, size: tight ? 32 : 38),
                                      title: name,
                                      trailing: SmallButton(
                                        key: Key('watchSignIn-$id'),
                                        label: _going == id ? t('Cancel') : t('Sign In'),
                                        job: _going == id ? null : Canopy.save,
                                        onTap: _going == null || _going == id ? () => _tap(id) : null,
                                      ),
                                    ),
                                ],
                              ),
                            ),
                            SizedBox(height: tight ? 6 : 10),
                            SmallButton(
                              key: const Key('watchDemo'),
                              label: t('Try A Demo'),
                              icon: Icons.play_circle_outline_rounded,
                              onTap: _going == null ? widget.viewer.startDemo : null,
                            ),
                          ],
                        ),
                      ],
                    );
                  },
                ),
              ),
            ],
          ),
        ),
      ),
    );
  }
}
