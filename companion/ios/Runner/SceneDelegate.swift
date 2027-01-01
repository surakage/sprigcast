import Flutter
import UIKit

class SceneDelegate: FlutterSceneDelegate {
  override func scene(
    _ scene: UIScene, willConnectTo session: UISceneSession, options connectionOptions: UIScene.ConnectionOptions
  ) {
    super.scene(scene, willConnectTo: session, options: connectionOptions)
    // an alert whose tap started the app
    if let press = connectionOptions.notificationResponse { AlertsChannel.shared.pressed(press) }
  }
}
