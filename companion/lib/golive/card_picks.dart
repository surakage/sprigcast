import 'dart:async';

import 'my_pictures.dart';
import 'stand_by.dart';

/// What the streamer picked for one of the cards viewers can see (user 2026-12-22: "change privacy, and the other
/// cards with your own, the deadzone, privacy and standby"): Stand By (a camera pause), Privacy (Privacy Lock, and
/// leaving the app) and Dead Zone (the signal is gone). Each keeps its own look, words and pictures on the phone.
class CardPicks {
  CardPicks(this.id, this.styles, {required this._keep, required this._changed});

  /// 'standby', 'privacy' or 'deadzone': also its settings' names (golive.ID.style, .line, .own, .pictures, .every).
  final String id;

  /// The drawn looks to pick from, besides Surprise Me and the streamer's own pictures.
  final List<String> styles;
  final void Function(String key, String? value) _keep;
  final void Function() _changed;

  /// A style id, Surprise Me, or [myPicturesStyle].
  String style = surprise;

  /// The words at the bottom: 'joke' (a new one each time), 'own' ([own]) or 'none'.
  String line = 'joke';
  String own = '';

  /// The streamer's own pictures (my_pictures.dart): file names in the app's own folder, and how often a set changes
  /// while the card shows ('pause' = a new one each time, else seconds; Stand By only).
  final List<String> pictures = [];
  String every = 'pause';

  /// This card with [other]'s own pictures and words (Same On All Three). A drawn look stays the card's own kind, so
  /// a privacy card never looks like a pause.
  CardPicks following(CardPicks other) => CardPicks(id, styles, keep: (_, _) {}, changed: () {})
    ..style = other.mine
        ? myPicturesStyle
        : style == myPicturesStyle
        ? surprise
        : style
    ..line = other.line
    ..own = other.own
    ..pictures.addAll(other.pictures);

  /// The card is one of the streamer's own pictures.
  bool get mine => style == myPicturesStyle && pictures.isNotEmpty;

  /// Next to the words on their own picture: 'none' leaves the picture with nothing on it.
  bool get bare => line == 'none';

  void load(Map<String, String> all) {
    pictures
      ..clear()
      ..addAll((all['golive.$id.pictures'] ?? '').split('\n').where((n) => n.isNotEmpty).take(myPicturesMost));
    final e = all['golive.$id.every'];
    every = myPictureEveryChoices.contains(e) ? e! : 'pause';
    final s = all['golive.$id.style'] ?? surprise;
    style = styles.contains(s) || (s == myPicturesStyle && pictures.isNotEmpty) ? s : surprise;
    final l = all['golive.$id.line'];
    line = ['joke', 'own', 'none'].contains(l) ? l! : 'joke';
    own = all['golive.$id.own'] ?? '';
  }

  /// Any null = unchanged.
  void set({String? style, String? line, String? own}) {
    if (style != null) _keep('golive.$id.style', this.style = style);
    if (line != null) _keep('golive.$id.line', this.line = line);
    if (own != null) {
      final o = own.trim();
      this.own = o.length > standByLineMost ? o.substring(0, standByLineMost) : o;
      _keep('golive.$id.own', this.own.isEmpty ? null : this.own);
    }
    _changed();
  }

  /// Adds picked pictures (already copied in) up to [myPicturesMost]; the first ones also pick My Pictures.
  void addPictures(List<String> names) {
    if (names.isEmpty) return;
    pictures.addAll(names.take(myPicturesMost - pictures.length));
    _keep('golive.$id.pictures', pictures.join('\n'));
    set(style: myPicturesStyle);
  }

  /// Drops one picture; with none left the card goes back to Surprise Me.
  void removePicture(String name) {
    if (!pictures.remove(name)) return;
    unawaited(dropMyPicture(name));
    _keep('golive.$id.pictures', pictures.isEmpty ? null : pictures.join('\n'));
    if (pictures.isEmpty && style == myPicturesStyle) {
      set(style: surprise);
    } else {
      _changed();
    }
  }

  void setEvery(String to) {
    if (!myPictureEveryChoices.contains(to)) return;
    every = to;
    _keep('golive.$id.every', to);
    _changed();
  }

  /// This time's words: a joke from [next], the streamer's own, or none.
  String words(String Function() next) => switch (line) {
    'own' => own,
    'none' => '',
    _ => next(),
  };
}
