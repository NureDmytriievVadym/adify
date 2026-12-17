package app.adify.android

import android.Manifest
import android.app.Activity
import android.content.ActivityNotFoundException
import android.content.ClipData
import android.content.ContentResolver
import android.content.Intent
import android.content.pm.PackageManager
import android.net.Uri
import android.os.Bundle
import android.provider.MediaStore
import android.provider.OpenableColumns
import android.provider.Settings
import androidx.core.content.FileProvider
import io.flutter.plugin.common.BinaryMessenger
import io.flutter.plugin.common.MethodCall
import io.flutter.plugin.common.MethodChannel
import java.io.File
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale
import java.util.UUID
import java.util.concurrent.Executors

/**
 * The device side of ADY-061: photos from the system camera and content shared from other apps.
 *
 * Every file is copied into Adify's cache first, because access to another app's content ends
 * with this activity while the user may still have to sign in or choose an order. Nothing is
 * validated here: the API decides what it accepts.
 *
 * Dart pulls shared content with `takeShared`; `sharedReady` only says that there is some, so
 * nothing is lost when the content arrives before Dart listens.
 */
internal class DeviceFiles(
    private val activity: Activity,
    messenger: BinaryMessenger,
) : MethodChannel.MethodCallHandler {
    private val channel = MethodChannel(messenger, "app.adify.android/device_files")
    private val io = Executors.newSingleThreadExecutor()
    private val folder = File(activity.cacheDir, "device-files")

    private var photo: File? = null
    private var photoResult: MethodChannel.Result? = null
    private var shared: Map<String, Any?>? = null

    init {
        channel.setMethodCallHandler(this)
    }

    fun dispose() {
        channel.setMethodCallHandler(null)
        io.shutdown()
    }

    /** A fresh start: files left from an earlier run are no longer needed. */
    fun start(intent: Intent) {
        io.execute { folder.deleteRecursively() }
        receive(intent)
    }

    fun save(state: Bundle) {
        photo?.let { state.putString(PHOTO_KEY, it.path) }
    }

    fun restore(state: Bundle) {
        photo = state.getString(PHOTO_KEY)?.let { File(it) }
    }

    override fun onMethodCall(call: MethodCall, result: MethodChannel.Result) {
        when (call.method) {
            "takePhoto" -> takePhoto(result)
            "takeShared" -> {
                result.success(shared)
                shared = null
            }
            "openAppSettings" -> {
                openAppSettings()
                result.success(null)
            }
            else -> result.notImplemented()
        }
    }

    // ------------------------------------------------------------------ camera

    private fun takePhoto(result: MethodChannel.Result) {
        if (photoResult != null) {
            // The camera is already opening; the first request gets the photo.
            result.success(null)
            return
        }
        photoResult = result
        if (activity.checkSelfPermission(Manifest.permission.CAMERA) ==
            PackageManager.PERMISSION_GRANTED
        ) {
            openCamera()
        } else {
            activity.requestPermissions(arrayOf(Manifest.permission.CAMERA), PERMISSION_REQUEST)
        }
    }

    fun onPermissionResult(requestCode: Int, grantResults: IntArray) {
        if (requestCode != PERMISSION_REQUEST || photoResult == null) return
        when {
            // The dialog was interrupted, which is not an answer.
            grantResults.isEmpty() -> finishPhoto { it.success(null) }
            grantResults[0] == PackageManager.PERMISSION_GRANTED -> openCamera()
            // Android will show the dialog again if the user asks for the camera once more.
            activity.shouldShowRequestPermissionRationale(Manifest.permission.CAMERA) ->
                finishPhoto { it.error("camera_denied", null, null) }
            else -> finishPhoto { it.error("camera_blocked", null, null) }
        }
    }

    private fun openCamera() {
        val file = newFile()
        val uri = FileProvider.getUriForFile(activity, "${activity.packageName}.device-files", file)
        val intent =
            Intent(MediaStore.ACTION_IMAGE_CAPTURE)
                .putExtra(MediaStore.EXTRA_OUTPUT, uri)
                .addFlags(
                    Intent.FLAG_GRANT_READ_URI_PERMISSION or
                        Intent.FLAG_GRANT_WRITE_URI_PERMISSION,
                )
        intent.clipData = ClipData.newRawUri("", uri)
        photo = file
        try {
            activity.startActivityForResult(intent, CAMERA_REQUEST)
        } catch (error: ActivityNotFoundException) {
            photo = null
            finishPhoto { it.error("camera_unavailable", null, null) }
        }
    }

    fun onActivityResult(requestCode: Int, resultCode: Int) {
        if (requestCode != CAMERA_REQUEST) return
        val file = photo
        photo = null
        if (resultCode != Activity.RESULT_OK || file == null) {
            file?.delete()
            finishPhoto { it.success(null) }
            return
        }
        if (file.length() == 0L) {
            file.delete()
            finishPhoto { it.error("camera_unavailable", null, null) }
            return
        }
        val time = SimpleDateFormat("yyyyMMdd-HHmmss", Locale.US).format(Date())
        val taken = describe(file, "photo-$time.jpg")
        if (photoResult != null) {
            finishPhoto { it.success(taken) }
        } else {
            // Android stopped Adify while the camera was open, so the screen that asked is
            // gone. Offer the photo like shared content: the user picks the order again.
            offer(listOf(taken), null, 0)
        }
    }

    private fun finishPhoto(answer: (MethodChannel.Result) -> Unit) {
        val result = photoResult ?: return
        photoResult = null
        answer(result)
    }

    private fun openAppSettings() {
        val details = Uri.fromParts("package", activity.packageName, null)
        activity.startActivity(Intent(Settings.ACTION_APPLICATION_DETAILS_SETTINGS, details))
    }

    // ------------------------------------------------------------------- share

    fun receive(intent: Intent) {
        if (intent.action != Intent.ACTION_SEND && intent.action != Intent.ACTION_SEND_MULTIPLE) {
            return
        }
        // Reopening Adify from the recent apps repeats a share that was handled before.
        if ((intent.flags and Intent.FLAG_ACTIVITY_LAUNCHED_FROM_HISTORY) != 0) return

        val uris = streams(intent)
        val text =
            intent.getCharSequenceExtra(Intent.EXTRA_TEXT)?.toString()?.trim()
                ?.takeIf { it.isNotEmpty() }
        io.execute {
            val files = uris.take(MAX_FILES).mapNotNull { copy(it) }
            activity.runOnUiThread { offer(files, text, uris.size - files.size) }
        }
    }

    @Suppress("DEPRECATION") // The typed replacements need API 33.
    private fun streams(intent: Intent): List<Uri> =
        if (intent.action == Intent.ACTION_SEND_MULTIPLE) {
            intent.getParcelableArrayListExtra<Uri>(Intent.EXTRA_STREAM).orEmpty()
        } else {
            listOfNotNull(intent.getParcelableExtra<Uri>(Intent.EXTRA_STREAM))
        }

    private fun copy(uri: Uri): Map<String, Any?>? {
        // Any app can send this intent. Reading only other apps' content keeps it from making
        // Adify upload Adify's own private files.
        val authority = uri.authority.orEmpty().substringAfterLast('@')
        if (uri.scheme != ContentResolver.SCHEME_CONTENT ||
            authority.startsWith(activity.packageName)
        ) {
            return null
        }
        val file = newFile()
        return try {
            val source = activity.contentResolver.openInputStream(uri) ?: return null
            source.use { input -> file.outputStream().use { input.copyTo(it) } }
            describe(file, displayName(uri))
        } catch (error: Exception) {
            // Revoked access, a full disk, or whatever the other app's provider throws.
            file.delete()
            null
        }
    }

    private fun displayName(uri: Uri): String {
        val columns = arrayOf(OpenableColumns.DISPLAY_NAME)
        val name =
            activity.contentResolver.query(uri, columns, null, null, null)?.use { cursor ->
                if (cursor.moveToFirst()) cursor.getString(0) else null
            }
        return (name ?: uri.lastPathSegment ?: "shared-file")
            .replace(Regex("[\\\\/\\p{Cntrl}]"), "_")
    }

    private fun offer(files: List<Map<String, Any?>>, text: String?, skipped: Int) {
        if (files.isEmpty() && text == null && skipped == 0) return
        shared = mapOf("files" to files, "text" to text, "skipped" to skipped)
        channel.invokeMethod("sharedReady", null)
    }

    /** The stored name is random; the name from the other app is only ever shown and sent. */
    private fun newFile(): File {
        folder.mkdirs()
        return File(folder, UUID.randomUUID().toString())
    }

    private fun describe(file: File, name: String): Map<String, Any?> =
        mapOf("path" to file.path, "name" to name, "size" to file.length())

    private companion object {
        const val CAMERA_REQUEST = 6101
        const val PERMISSION_REQUEST = 6102
        const val MAX_FILES = 10
        const val PHOTO_KEY = "adify.photo"
    }
}
