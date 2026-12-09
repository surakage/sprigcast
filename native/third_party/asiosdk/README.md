# ASIO SDK (Steinberg), GPLv3

`common/asio.h`, `common/asiosys.h` and `common/iasiodrv.h`, unchanged, from Steinberg's official ASIO SDK 2.3.4
(`ASIO-SDK_2.3.4_2025-10-15.zip`, from https://www.steinberg.net/asiosdk , SHA-256
d5ebf0c20dd2c5f43771fd0c1418f4b361bf52434ee670097cfa6b3a335e2eca). Since 2.3.4 the SDK is dual licensed;
SprigCast (GPL-3.0-or-later) uses it under the **GNU General Public License version 3** option. Steinberg's
license files are kept as they came: `LICENSE.txt` and `common/LICENSE.txt`.

Only these three headers are used, by `native/core/src/asio_host.cpp` on Windows only: the ASIO driver interface
an app talks to. Drivers are found in the registry and loaded by COM as Steinberg describes; nothing else from the
SDK (its driver samples, host helpers, logo artwork) is copied. Nothing in this folder is built on its own.

ASIO is a trademark of Steinberg Media Technologies GmbH. SprigCast uses the word only, never the logo.
