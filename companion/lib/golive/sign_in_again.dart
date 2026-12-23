// Sign In Again: a place's kept sign-in that ran out (or needs another permission) is made new in one tap, with the
// key, Go Live Here, titles and tags left as they are (user 2026-12-23: "right now i have to sign out and sign back in").
import 'package:material_ui/material_ui.dart';

import '../feel.dart';
import '../i18n.dart';
import '../log.dart';
import '../ui/kit.dart';
import '../ui/theme.dart';
import 'phone_live.dart';
import 'sign_in.dart';

class SignInAgain extends StatefulWidget {
  const SignInAgain({super.key, required this.setup, required this.place, this.row = false, this.done, this.signIn});
  final GoSetup setup;
  final String place;

  /// A quiet row in a list, for a sign-in that still works.
  final bool row;

  /// Signed in again.
  final VoidCallback? done;

  /// Tests: makes the sign-in (default: the real one).
  final KeySignIn Function()? signIn;

  @override
  State<SignInAgain> createState() => _SignInAgainState();
}

class _SignInAgainState extends State<SignInAgain> {
  KeySignIn? _run;
  String? _said;

  Future<void> _go() async {
    Buzz.selectionClick();
    _run?.cancel();
    final run = widget.signIn?.call() ?? KeySignIn();
    setState(() {
      _run = run;
      _said = null;
    });
    try {
      final got = await run.fetch(widget.place, saved: widget.setup.keys[widget.place]);
      widget.setup.keepAgain(widget.place, got);
      PhoneLog.add('${widget.place}: signed in again');
      if (!mounted) return;
      Buzz.mediumImpact();
      widget.done?.call();
    } catch (e) {
      if (mounted && _run == run) setState(() => _said = '$e');
    } finally {
      if (mounted && _run == run) setState(() => _run = null);
    }
  }

  @override
  void dispose() {
    _run?.cancel();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final name = goPlace(widget.place).name;
    final waiting = _run == null ? null : t('Waiting for {0}…', [name]);
    final stop = TextButton(
      key: const Key('stopAgain'),
      onPressed: () => _run?.cancel(),
      child: Text(
        t('Stop Waiting'),
        style: TextStyle(color: Canopy.text, fontWeight: FontWeight.w800),
      ),
    );
    if (widget.row) {
      return KitRow(
        key: const Key('signInAgain'),
        title: t('Sign In Again'),
        sub: waiting ?? _said,
        subColor: waiting == null ? Canopy.warn : null,
        keepSub: _run != null || _said != null,
        trailing: _run != null ? stop : Icon(Icons.refresh_rounded, color: Canopy.muted),
        onTap: _go,
      );
    }
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      mainAxisSize: MainAxisSize.min,
      children: [
        CanopyButton.job(
          Canopy.apply,
          key: const Key('signInAgain'),
          icon: Icons.refresh_rounded,
          label: _run != null ? t('Try Again') : t('Sign In Again'),
          onTap: _go,
        ),
        if (waiting != null)
          Row(
            children: [
              const SizedBox(width: 2),
              Expanded(
                child: Text(
                  waiting,
                  style: TextStyle(color: Canopy.muted, fontWeight: FontWeight.w700, fontSize: 14),
                ),
              ),
              stop,
            ],
          ),
        if (_said case final said?) ...[
          const SizedBox(height: 8),
          Text(
            said,
            style: TextStyle(color: Canopy.warn, fontWeight: FontWeight.w700, fontSize: 14),
          ),
        ],
      ],
    );
  }
}
