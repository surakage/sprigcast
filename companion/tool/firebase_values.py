"""Makes android/app/src/main/res/values/firebase.xml from Firebase's google-services.json, for the phone's alerts.

  python3 tool/firebase_values.py PATH/google-services.json

What Google's Gradle plugin would write at each build, written once instead (that plugin runs behind new Android
Gradle versions). Only this app's entry (com.slothbloom.sprigcast_companion) is used. These are Firebase's public
app settings, not a secret: they name the project, and Firebase lets only this app's package use them. The
service account that SENDS alerts stays with the relay, never in the app.
"""
import json
import pathlib
import sys
from xml.sax.saxutils import escape

PACKAGE = 'com.slothbloom.sprigcast_companion'
OUT = pathlib.Path(__file__).resolve().parent.parent / 'android/app/src/main/res/values/firebase.xml'


def main(path):
    data = json.loads(pathlib.Path(path).read_text(encoding='utf-8'))
    app = next(c for c in data['client'] if c['client_info']['android_client_info']['package_name'] == PACKAGE)
    project = data['project_info']
    values = {
        'google_app_id': app['client_info']['mobilesdk_app_id'],
        'gcm_defaultSenderId': project['project_number'],
        'google_api_key': app['api_key'][0]['current_key'],
        'google_crash_reporting_api_key': app['api_key'][0]['current_key'],
        'project_id': project['project_id'],
        'google_storage_bucket': project.get('storage_bucket', ''),
    }
    lines = ['<?xml version="1.0" encoding="utf-8"?>',
             '<!-- Firebase settings for the PC alerts (Alerts.kt), made by tool/firebase_values.py. Not a secret. -->',
             '<resources>']
    lines += [f'    <string name="{k}" translatable="false">{escape(v)}</string>' for k, v in values.items() if v]
    lines.append('</resources>')
    OUT.write_text('\n'.join(lines) + '\n', encoding='utf-8')
    print(f'wrote {OUT}')


if __name__ == '__main__':
    main(sys.argv[1])
