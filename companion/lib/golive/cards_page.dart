// My Cards: what viewers see in place of the picture. Stand By (you paused), Privacy (the lock, and leaving the app)
// and Dead Zone (your signal is gone), one at a time with a big picture of how it looks.
import 'dart:io' show File;
import 'dart:ui' as ui;

import 'package:material_ui/material_ui.dart';

import '../feel.dart';
import '../i18n.dart';
import '../log.dart';
import '../ui/kit.dart';
import '../ui/theme.dart';
import 'card_picks.dart';
import 'my_pictures.dart';
import 'phone_live.dart';
import 'privacy_card.dart';
import 'setup.dart';
import 'stand_by.dart';

class CardsPage extends StatefulWidget {
  const CardsPage({super.key, this.setup});
  final GoSetup? setup;

  @override
  State<CardsPage> createState() => _CardsPageState();
}

class _CardsPageState extends State<CardsPage> {
  late final GoSetup setup = widget.setup ?? goSetup;
  late final cards = [
    (setup.standBy, t('Stand By')),
    (setup.privacyCard, t('Privacy')),
    if (!GoSetup.iPhone) (setup.deadCard, t('Dead Zone')),
  ];
  int at = 0;
  late final _pages = PageController();
  String? _folder;
  bool _picking = false;

  /// The privacy pictures, small, only while this page is open.
  final _art = <String, ui.Image>{};

  CardPicks get picks => cards[at].$1;

  @override
  void initState() {
    super.initState();
    myPicturesFolder().then((d) {
      if (mounted) setState(() => _folder = d.path);
    }, onError: (_) {});
    _loadArt();
  }

  Future<void> _loadArt() async {
    for (final id in setup.privacyCard.styles) {
      final pic = await privacyPicture(id, size: 400);
      if (!mounted) return pic?.dispose();
      if (pic != null) setState(() => _art[id] = pic);
    }
  }

  @override
  void dispose() {
    for (final pic in _art.values) {
      pic.dispose();
    }
    _pages.dispose();
    super.dispose();
  }

  File? _file(String name) => _folder == null ? null : File('$_folder/$name');

  void _go(int i) {
    Buzz.selectionClick();
    _pages.animateToPage(i, duration: const Duration(milliseconds: 220), curve: Curves.easeOut);
  }

  Future<void> _add() async {
    if (_picking) return;
    setState(() => _picking = true);
    try {
      picks.addPictures(await pickMyPictures(myPicturesMost - picks.pictures.length));
    } catch (e) {
      PhoneLog.add('cards: photo picker failed (${e.runtimeType})');
    }
    if (mounted) setState(() => _picking = false);
  }

  /// The card itself, drawn the way viewers get it.
  Widget _big(CardPicks card) {
    final p = setup.cardFor(card);
    final words = switch (p.line) {
      'own' => p.own,
      'none' => '',
      _ => cardJoke(p.id),
    };
    final style = p.mine
        ? myPicturesStyle
        : p.styles.contains(p.style)
        ? p.style
        : p.styles.first;
    return FittedBox(
      child: SizedBox(
        width: 640,
        height: 360,
        child: p.mine
            ? Stack(
                fit: StackFit.expand,
                children: [
                  if (_file(p.pictures.first) case final f?)
                    Image(image: ResizeImage(myPictureImage(f), width: 900), fit: BoxFit.cover, gaplessPlayback: true),
                  if (words.isNotEmpty)
                    Align(
                      alignment: Alignment.bottomCenter,
                      child: Container(
                        width: 640,
                        color: const Color(0xA6000000),
                        padding: const EdgeInsets.symmetric(vertical: 14, horizontal: 20),
                        child: Text(
                          words,
                          textAlign: TextAlign.center,
                          style: const TextStyle(color: Colors.white, fontSize: 24, fontWeight: FontWeight.w800),
                        ),
                      ),
                    ),
                ],
              )
            : CustomPaint(
                painter: CardPainter(style, words: words, art: _art[style]),
              ),
      ),
    );
  }

  Widget _framed(Widget child, {bool on = false, double r = 16}) => Container(
    clipBehavior: Clip.antiAlias,
    decoration: BoxDecoration(color: Canopy.button, borderRadius: BorderRadius.circular(r)),
    foregroundDecoration: BoxDecoration(
      borderRadius: BorderRadius.circular(r),
      border: Border.all(color: on ? Canopy.pickRing : Canopy.buttonEdge, width: on ? 3 : 1.5),
    ),
    child: child,
  );

  Widget _thumb(String id, String name, Widget picture, VoidCallback onTap) {
    final on = picks.style == id;
    return Semantics(
      button: true,
      selected: on,
      label: name,
      excludeSemantics: true,
      child: GestureDetector(
        key: Key('standBy-$id'),
        onTap: () {
          Buzz.selectionClick();
          onTap();
        },
        child: SizedBox(
          width: 92,
          child: Column(
            children: [
              SizedBox(
                width: 92,
                height: 56,
                child: _framed(SizedBox.expand(child: picture), on: on, r: 12),
              ),
              const SizedBox(height: 4),
              FittedBox(
                fit: BoxFit.scaleDown,
                child: Text(
                  name,
                  style: TextStyle(fontSize: 13, fontWeight: FontWeight.w800, color: on ? Canopy.bright : Canopy.muted),
                ),
              ),
            ],
          ),
        ),
      ),
    );
  }

  @override
  Widget build(BuildContext context) => KitPage(
    title: t('My Cards'),
    child: ListenableBuilder(
      listenable: setup,
      builder: (context, _) {
        final tight = small(context);
        final p = picks;
        final follows = setup.sameCards && p != setup.standBy;
        return EvenPage(
          children: [
            // the three cards, as words with a line under the one shown
            // all three shrink together where they don't fit
            FittedBox(
              fit: BoxFit.scaleDown,
              child: Row(
                key: const Key('cardsPick'),
                mainAxisSize: MainAxisSize.min,
                children: [
                  for (final (i, (_, name)) in cards.indexed)
                    Semantics(
                      button: true,
                      selected: i == at,
                      child: GestureDetector(
                        key: Key('card-${cards[i].$1.id}'),
                        behavior: HitTestBehavior.opaque,
                        onTap: () => _go(i),
                        child: Container(
                          margin: const EdgeInsets.symmetric(horizontal: 12),
                          padding: const EdgeInsets.symmetric(vertical: 6),
                          decoration: BoxDecoration(
                            border: Border(
                              bottom: BorderSide(color: i == at ? Canopy.pick : Colors.transparent, width: 3),
                            ),
                          ),
                          child: Text(
                            name,
                            style: TextStyle(
                              fontWeight: FontWeight.w800,
                              fontSize: 16.5,
                              color: i == at ? Canopy.bright : Canopy.muted,
                            ),
                          ),
                        ),
                      ),
                    ),
                ],
              ),
            ),
            Column(
              children: [
                LayoutBuilder(
                  builder: (context, box) {
                    // small phones: a little lower than the full width, so everything stays on one screen
                    final h = (box.maxWidth * 9 / 16).clamp(0.0, tight ? 150.0 : 260.0);
                    return SizedBox(
                      height: h,
                      child: PageView(
                        controller: _pages,
                        onPageChanged: (i) => setState(() => at = i),
                        children: [
                          for (final (card, _) in cards)
                            Center(
                              child: AspectRatio(aspectRatio: 16 / 9, child: _framed(_big(card), r: 18)),
                            ),
                        ],
                      ),
                    );
                  },
                ),
                const SizedBox(height: 10),
                Text(
                  switch (p.id) {
                    'privacy' => t('Viewers see this during Privacy Lock and when you leave the app.'),
                    'deadzone' => t('Viewers see this when your signal drops, until it comes back.'),
                    _ => t('Viewers see this when you pause the camera. Your mic stays on.'),
                  },
                  textAlign: TextAlign.center,
                  style: TextStyle(color: Canopy.muted, fontSize: 13.5, fontWeight: FontWeight.w700),
                ),
              ],
            ),
            if (follows)
              ListCard(children: [KitRow(title: t('Uses Your Stand By Pictures And Words'))])
            else ...[
              Group(
                label: t('Picture'),
                child: SizedBox(
                  height: 56 + 4 + MediaQuery.textScalerOf(context).scale(13) * 1.5,
                  child: ListView(
                    key: const Key('standByStyles'),
                    scrollDirection: Axis.horizontal,
                    children: [
                      _thumb(
                        surprise,
                        t('Shuffle'),
                        Icon(Icons.shuffle_rounded, color: Canopy.bright),
                        () => p.set(style: surprise),
                      ),
                      const SizedBox(width: 9),
                      _thumb(
                        myPicturesStyle,
                        t('Mine'),
                        _picking
                            ? Padding(
                                padding: const EdgeInsets.all(16),
                                child: Center(child: CircularProgressIndicator(strokeWidth: 2.5, color: Canopy.add)),
                              )
                            : p.pictures.isEmpty || _file(p.pictures.first) == null
                            ? Icon(Icons.add_photo_alternate_rounded, color: Canopy.add, size: 28)
                            : Image(
                                image: ResizeImage(myPictureImage(_file(p.pictures.first)!), width: 240),
                                fit: BoxFit.cover,
                                gaplessPlayback: true,
                              ),
                        () => p.pictures.isEmpty ? _add() : p.set(style: myPicturesStyle),
                      ),
                      for (final id in p.styles) ...[
                        const SizedBox(width: 9),
                        _thumb(
                          id,
                          cardName(id),
                          RepaintBoundary(
                            child: FittedBox(
                              fit: BoxFit.fill,
                              child: SizedBox(
                                width: 320,
                                height: 180,
                                child: CustomPaint(painter: CardPainter(id, art: _art[id])),
                              ),
                            ),
                          ),
                          () => p.set(style: id),
                        ),
                      ],
                    ],
                  ),
                ),
              ),
              if (p.mine)
                ListCard(
                  children: [
                    KitRow(
                      key: const Key('myPictures'),
                      title: t('My Pictures'),
                      sub: p.pictures.length == 1 ? t('One picture') : t('{0} pictures', [p.pictures.length]),
                      onTap: _pictures,
                    ),
                  ],
                ),
              Group(
                label: t('Words'),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.stretch,
                  children: [
                    Picks<String>(
                      items: [('joke', t('Joke')), ('own', t('My Own')), ('none', t('None'))],
                      value: p.line,
                      onPick: (l) => p.set(line: l),
                    ),
                    if (p.line == 'own') ...[
                      const SizedBox(height: 8),
                      _OwnWords(key: ValueKey('own-${p.id}'), picks: p),
                    ],
                  ],
                ),
              ),
            ],
            ListCard(
              children: [
                SwitchRow(
                  key: const Key('sameCards'),
                  title: cards.length > 2 ? t('Same On All Three') : t('Same On Both'),
                  sub: t('Your Stand By pictures and words'),
                  value: setup.sameCards,
                  onChanged: setup.setSameCards,
                ),
              ],
            ),
          ],
        );
      },
    ),
  );

  /// The streamer's own pictures: take one away, add more, and how often a set changes.
  Future<void> _pictures() {
    final p = picks;
    return showKitSheet<void>(
      context,
      (context) => ListenableBuilder(
        listenable: setup,
        builder: (context, _) => KitSheet(
          title: t('My Pictures'),
          sub: p.pictures.length > 1 ? t('One at a time, never the same twice in a row.') : null,
          closeLabel: t('Done'),
          children: [
            Wrap(
              spacing: 10,
              runSpacing: 10,
              children: [
                for (final name in p.pictures)
                  SizedBox(
                    width: 100,
                    height: 62,
                    child: Stack(
                      fit: StackFit.expand,
                      children: [
                        Padding(
                          padding: const EdgeInsets.only(top: 6, right: 6),
                          child: _framed(
                            _file(name) == null
                                ? const SizedBox()
                                : Image(
                                    image: ResizeImage(myPictureImage(_file(name)!), width: 220),
                                    fit: BoxFit.cover,
                                    gaplessPlayback: true,
                                  ),
                            r: 12,
                          ),
                        ),
                        Positioned(
                          right: 0,
                          top: 0,
                          child: Semantics(
                            button: true,
                            label: t('Remove'),
                            child: GestureDetector(
                              key: Key('myPictureRemove-$name'),
                              onTap: () {
                                Buzz.selectionClick();
                                p.removePicture(name);
                                if (p.pictures.isEmpty) Navigator.pop(context);
                              },
                              child: Container(
                                width: 26,
                                height: 26,
                                decoration: BoxDecoration(color: Canopy.remove.fill, shape: BoxShape.circle),
                                child: Icon(Icons.close_rounded, size: 17, color: Canopy.remove.ink),
                              ),
                            ),
                          ),
                        ),
                      ],
                    ),
                  ),
              ],
            ),
            if (p.pictures.length > 1 && p.id == 'standby')
              Group(
                label: t('Change Picture'),
                keep: true,
                child: Picks<String>(
                  items: [
                    for (final e in myPictureEveryChoices) (e, e == 'pause' ? t('Each Pause') : t('{0} s', [e])),
                  ],
                  value: p.every,
                  onPick: p.setEvery,
                ),
              ),
            if (p.pictures.length < myPicturesMost)
              BigButton(
                key: const Key('myPicturesAdd'),
                label: t('Add Pictures'),
                icon: Icons.add_rounded,
                onTap: _add,
              ),
          ],
        ),
      ),
    );
  }
}

class _OwnWords extends StatefulWidget {
  const _OwnWords({super.key, required this.picks});
  final CardPicks picks;

  @override
  State<_OwnWords> createState() => _OwnWordsState();
}

class _OwnWordsState extends State<_OwnWords> {
  late final c = TextEditingController(text: widget.picks.own);

  @override
  void dispose() {
    c.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => TextField(
    key: const Key('standByOwn'),
    controller: c,
    maxLength: standByLineMost,
    textCapitalization: TextCapitalization.sentences,
    style: TextStyle(color: Canopy.bright, fontWeight: FontWeight.w700),
    decoration: kitBox(hint: t('Your line, like "Back in a leaf"'), counter: ''),
    onChanged: (v) => widget.picks.set(own: v),
  );
}
