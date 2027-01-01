// Share To My PC (Petal's layout 1): the old Share tab as a page, one tap from the Stream tab. The camera or the
// phone's screen goes to SprigCast on the PC as a leaf; picked like a camera app's modes.
import 'package:material_ui/material_ui.dart';

import '../api/model.dart';
import '../feel.dart';
import '../i18n.dart';
import 'camera_tab.dart';
import 'chat_bubble.dart';
import 'kit.dart';
import 'theme.dart';

/// Opens Share To My PC on the camera, or on the screen.
Future<void> openSharePage(BuildContext context, CompanionModel m, ChatBubbleFeed? bubble, {bool screen = false}) =>
    openPage(context, SharePage(model: m, bubble: bubble, screen: screen));

class SharePage extends StatefulWidget {
  const SharePage({super.key, required this.model, this.bubble, this.screen = false});
  final CompanionModel model;
  final ChatBubbleFeed? bubble;
  final bool screen;

  @override
  State<SharePage> createState() => _SharePageState();
}

class _SharePageState extends State<SharePage> {
  late bool screen = widget.screen;

  @override
  Widget build(BuildContext context) {
    final m = widget.model;
    final modes = Row(
      key: const Key('sharePick'),
      mainAxisAlignment: MainAxisAlignment.center,
      children: [
        for (final (isScreen, label) in [(false, t('Camera')), (true, t('Screen'))])
          Semantics(
            button: true,
            selected: screen == isScreen,
            child: InkWell(
              key: Key(isScreen ? 'share-screen' : 'share-camera'),
              borderRadius: BorderRadius.circular(999),
              onTap: () {
                Buzz.selectionClick();
                setState(() => screen = isScreen);
              },
              child: Container(
                padding: const EdgeInsets.symmetric(horizontal: 20, vertical: 8),
                decoration: BoxDecoration(
                  color: screen == isScreen ? Canopy.pick : Colors.transparent,
                  borderRadius: BorderRadius.circular(999),
                ),
                child: Text(
                  label,
                  style: TextStyle(
                    fontWeight: FontWeight.w800,
                    fontSize: 15.5,
                    color: screen == isScreen ? Canopy.pickText : Canopy.text,
                  ),
                ),
              ),
            ),
          ),
      ],
    );
    return KitPage(
      title: t('Share To My PC'),
      child: screen
          ? CameraTab(key: const ValueKey('screen'), model: m, screen: true, bubble: widget.bubble, modes: modes)
          : CameraTab(key: const ValueKey('camera'), model: m, modes: modes),
    );
  }
}
