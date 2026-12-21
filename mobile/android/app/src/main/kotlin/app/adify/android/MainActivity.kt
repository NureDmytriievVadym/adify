package app.adify.android

import android.content.Intent
import android.os.Bundle
import io.flutter.embedding.android.FlutterActivity
import io.flutter.embedding.engine.FlutterEngine

/**
 * Hosts Flutter and passes photos and shared files to Dart (ADY-061).
 *
 * App Links (ADY-063) need no code here: FlutterActivity turns a VIEW intent into Flutter route
 * information, at launch and in onNewIntent, and the Dart router reads it.
 */
class MainActivity : FlutterActivity() {
    private var deviceFiles: DeviceFiles? = null
    private var links: Links? = null

    override fun configureFlutterEngine(flutterEngine: FlutterEngine) {
        super.configureFlutterEngine(flutterEngine)
        deviceFiles = DeviceFiles(this, flutterEngine.dartExecutor.binaryMessenger)
        links = Links(this, flutterEngine.dartExecutor.binaryMessenger)
    }

    override fun cleanUpFlutterEngine(flutterEngine: FlutterEngine) {
        deviceFiles?.dispose()
        deviceFiles = null
        links?.dispose()
        links = null
        super.cleanUpFlutterEngine(flutterEngine)
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        // Attaches the engine, so configureFlutterEngine has run when this returns.
        super.onCreate(savedInstanceState)
        if (savedInstanceState == null) {
            deviceFiles?.start(intent)
        } else {
            // Android recreated the activity: the launch intent was handled already.
            deviceFiles?.restore(savedInstanceState)
        }
    }

    override fun onSaveInstanceState(outState: Bundle) {
        super.onSaveInstanceState(outState)
        deviceFiles?.save(outState)
    }

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        deviceFiles?.receive(intent)
    }

    override fun onActivityResult(requestCode: Int, resultCode: Int, data: Intent?) {
        super.onActivityResult(requestCode, resultCode, data)
        deviceFiles?.onActivityResult(requestCode, resultCode)
    }

    override fun onRequestPermissionsResult(
        requestCode: Int,
        permissions: Array<String>,
        grantResults: IntArray,
    ) {
        super.onRequestPermissionsResult(requestCode, permissions, grantResults)
        deviceFiles?.onPermissionResult(requestCode, grantResults)
    }
}
