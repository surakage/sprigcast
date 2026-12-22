// Scratch, never merged: shows the size, safe edges and fold iOS gives the app, and paints the fold.
import 'package:flutter/services.dart';
import 'package:material_ui/material_ui.dart';

void main() {
  WidgetsFlutterBinding.ensureInitialized();
  const channel = MethodChannel('sprigcast/device');
  final fold = ValueNotifier<Map<Object?, Object?>?>(null);
  final pad = ValueNotifier<Object?>('?');
  channel.setMethodCallHandler((c) async => fold.value = c.arguments as Map<Object?, Object?>?);
  runApp(
    MaterialApp(
      home: Scaffold(
        backgroundColor: Colors.teal,
        body: Builder(
          builder: (context) {
            final m = MediaQuery.of(context);
            return ListenableBuilder(
              listenable: Listenable.merge([fold, pad]),
              builder: (context, _) {
                final f = fold.value;
                double at(String k) => (f![k]! as num).toDouble();
                return Stack(
                  children: [
                    if (f != null)
                      Positioned(
                        left: at('x'),
                        top: at('y'),
                        width: at('width'),
                        height: at('height'),
                        child: const ColoredBox(color: Colors.orange),
                      ),
                    Center(
                      child: Text(
                        'size ${m.size}\npadding ${m.padding}\nfold $f\nisPad ${pad.value}',
                        style: const TextStyle(fontSize: 18, color: Colors.white),
                      ),
                    ),
                  ],
                );
              },
            );
          },
        ),
      ),
    ),
  );
  Future.delayed(const Duration(seconds: 1), () async {
    pad.value = await channel.invokeMethod('isPad');
    fold.value = await channel.invokeMethod('fold');
  });
}
