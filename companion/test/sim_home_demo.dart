// Scratch, never merged: the real Home with the tests' pretend PC, for simulator pictures. Each start shows the next tab.
import 'dart:io';

import 'package:flutter/widgets.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:material_ui/material_ui.dart';
import 'package:sprigcast_companion/api/client.dart';
import 'package:sprigcast_companion/api/model.dart';
import 'package:sprigcast_companion/feel.dart';
import 'package:sprigcast_companion/i18n.dart';
import 'package:sprigcast_companion/ui/form.dart';
import 'package:sprigcast_companion/ui/home.dart';
import 'package:sprigcast_companion/ui/theme.dart';
import 'package:sprigcast_companion/whats_new.dart';

import 'new_look_test.dart' show gardenPc, previewPng;

const _png =
    'iVBORw0KGgoAAAANSUhEUgAAAeAAAAEOBAMAAACjtNlUAAAAG1BMVEXm7un1yFrgsIo+jk7meDw6bqo+WIhGVE4oQmpxCeIzAAAEnklEQVR42u2dPXLaQBiGl09iaE2VGR8is5NcgIIDqPE9OAr3oNEBXHAEnyB1OrtlRIYUiY2CJe2vFN5P7xaAdkYann3eb7XS2GjxZObVxBCYwAQmMIEJTGACE5jABCYwgQlMYAITmMAEJjCBCUxgAhOYwATubCXUt302xpSb2Rg+P19f5wB8PrY8zwD4gzeNGAf42PNZK/C5d0Mp8HFgSyPweXBTIfDRsa0N+Ozs4NISG/jo0UPDwMBnry4aJjAM8NGzj4YJTGACE5jABCZwctt49tEwgUGAS68uGgYG3uSas2gYpYhL5cCfErzRDlxmEoxTw5s8gnGAyzyCgWbpTRbBQMCtv97ZzmMt/UGcwgu18Ci319ecy/I7btv0Q3BpSWACE5jABCYwgQlMYAITmMAEJjCBCUxgAhOYwFDAxdyArZ0XcAGvOBDYGmPnBFzgV7GECkZXLKGC0RVLsGBwxRIsGFyxhAvGVizhgrEVS4RgaMUSIRhascQIRlYsMYKRFUuUYGDFEiUYWLHECcZVLHGCcRVLpGBYxRIpGFaxxApGVSyxglEVS7RgUMUSLRhUscQLxlQs8YIxFUuCYEjFkiAYUrGkCEZULCmCERVLkmBAxZIkGFCxmESDVhewWyCa4jLZn32Z6Ks2deSOy8rbsI++qRQf6uiROngDexXoNFXcpOxce0baT14xUZ5Xu8h9T/umrrwMe7qbQnECr1ntWvmQDOqKKQIdz2vMancNteQwN4XiXcrOK69Jy1/c+IrrVeJwNR7AAd7s6InOMAm4gEO0Ffed6HamJY81nBW15JFW3HcJt4pYMjmz6IZDlRXowMHGLDZwuLACGzjCl0UGjtFVIANH2bK4wHGyMBSXPzo6n+KO9bX+TxBNbW7uXHW0v6CddzwOBqr9+brN4Sm+hgF5fT2JHl4/YnjgpuuiVzHwv3fnPe7VowPXA741AjeOAVAHXDtHQOFpKc/18AhtsV6v1+txE+3O9HTAiwdjjDHrURPtzjQjPVp7uHkfJ9HOTNMw9EnJo4hpmMBA60qfWYuGCUxgAhOYwAQmMIE92rK7u6JhAqO2KiDoNKxm1qpoWBFwFVzC4MDL4EQz0uO1t5v3cTK91F3Dn/lciZ7wMYCXtwdjjHnNPG3V5v3pgM8+gqd87uHldQzFVf3+MMSteV5W9wQ8Tms/6HK70H/xcHnr39IIfEvoJhZVvB7E2MAddBfNwBfPQdAC3B1fR6hFV6DdoRZlgXaGWtQJdigWfYKHFYs+wcOKRaHgwcEQhYIHR4O3eDQkesi/aEz00HiISsEDA8IaVpHogQjQsI4S7s+A6Ex0/5gw0koS3ZsCGlZSwr0xoGECg85ZfcGnYQKDTtJ9yadhAqNO0j3Rp2ECExjkrNRT7DRMYAITmMD3sdDqns9pmMAEJjCBCUzgwGZPqUfYv//6Nd5/tSzWs4j0Pm33Exhwhl9jt1iGU4v4o4RxZul9nkSjABfmlEB82l+fyYBi2CYQn/atSWDxHYT410tKQCzeSqtIy8f1OI8oxI9ffsaO1bf2ugUl0rx4IDCBCUxgAhOYwAQmMIEJPGn7DV97uzbi0k0rAAAAAElFTkSuQmCC';

Future<void> main() async {
  WidgetsFlutterBinding.ensureInitialized();
  previewPng = _png;
  final count = File('${Directory.systemTemp.path}/runs');
  final run = count.existsSync() ? int.parse(count.readAsStringSync()) : 0;
  count.writeAsStringSync('${run + 1}');
  final tab = const [0, 1, 4, 2, 6][run % 5];
  const keep = FlutterSecureStorage();
  for (final (k, v) in [('whatsNewSeen', whatsNew.first.id), ('firstRunSeen', 'yes'), ('buttonsMoved', 'yes')]) {
    await keep.write(key: k, value: v).catchError((_) {});
  }
  restOrientation();
  await Future.wait([loadLanguage(), feel.load(), loadDevice()]);
  final pc = gardenPc(live: true);
  final model = CompanionModel(
    SprigCastClient(host: 'pc', port: 4455, key: 'k', events: CompanionModel.wanted, socket: pc.connect),
  );
  final dark = WidgetsBinding.instance.platformDispatcher.platformBrightness == Brightness.dark;
  Canopy.use(dark);
  runApp(
    MaterialApp(
      debugShowCheckedModeBanner: false,
      theme: Canopy.theme(),
      builder: (context, child) => FormWatcher(
        child: WithDuoFold(child: Builder(builder: (context) => fitTextToScreen(context, child))),
      ),
      home: Home(model: model, onForget: () {}, startTab: tab),
    ),
  );
  model.client.connect();
}
