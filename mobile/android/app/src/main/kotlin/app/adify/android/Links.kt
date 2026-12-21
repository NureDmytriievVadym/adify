package app.adify.android

import android.app.Activity
import android.content.ActivityNotFoundException
import android.content.ComponentName
import android.content.Intent
import android.content.pm.PackageManager
import android.net.Uri
import android.os.Bundle
import io.flutter.plugin.common.BinaryMessenger
import io.flutter.plugin.common.MethodCall
import io.flutter.plugin.common.MethodChannel

/**
 * The device side of ADY-063: the share sheet for listing links, and the website for links that
 * Android sent to Adify but that have no screen in the app (`/listings/mine`).
 *
 * Opening the website is not a plain ACTION_VIEW: Adify is the verified handler for those paths,
 * so Android would hand the link straight back. The intent names a browser package instead, and
 * carries the Custom Tabs session extra so that browsers which support Custom Tabs show the page
 * over Adify. No androidx.browser dependency is needed for that.
 */
internal class Links(
    private val activity: Activity,
    messenger: BinaryMessenger,
) : MethodChannel.MethodCallHandler {
    private val channel = MethodChannel(messenger, "app.adify.android/links")

    init {
        channel.setMethodCallHandler(this)
    }

    fun dispose() {
        channel.setMethodCallHandler(null)
    }

    override fun onMethodCall(call: MethodCall, result: MethodChannel.Result) {
        when (call.method) {
            "openWebsite" -> {
                val url = call.argument<String>("url")
                result.success(url != null && openWebsite(Uri.parse(url)))
            }
            "share" -> {
                share(call.argument<String>("text").orEmpty(), call.argument<String>("subject"))
                result.success(null)
            }
            else -> result.notImplemented()
        }
    }

    private fun openWebsite(url: Uri): Boolean {
        if (url.scheme != "https" && url.scheme != "http") return false
        // Without a browser to name, the link would come back to Adify and loop.
        val browser = browserPackage() ?: return false
        val intent =
            Intent(Intent.ACTION_VIEW, url)
                .addCategory(Intent.CATEGORY_BROWSABLE)
                .setPackage(browser)
                .putExtras(Bundle().apply { putBinder(CUSTOM_TABS_SESSION, null) })
        return try {
            activity.startActivity(intent)
            true
        } catch (error: ActivityNotFoundException) {
            false
        }
    }

    /** The default browser, or any browser when the user has not chosen one. */
    private fun browserPackage(): String? {
        val probe =
            Intent(Intent.ACTION_VIEW, Uri.parse("https://example.com/"))
                .addCategory(Intent.CATEGORY_BROWSABLE)
        val packages = activity.packageManager
        val default =
            packages.resolveActivity(probe, PackageManager.MATCH_DEFAULT_ONLY)
                ?.activityInfo?.packageName
        // "android" is the chooser shown when there is no default.
        if (default != null && default != "android" && default != activity.packageName) {
            return default
        }
        return packages.queryIntentActivities(probe, PackageManager.MATCH_ALL)
            .map { it.activityInfo.packageName }
            .firstOrNull { it != activity.packageName }
    }

    private fun share(text: String, subject: String?) {
        val send =
            Intent(Intent.ACTION_SEND)
                .setType("text/plain")
                .putExtra(Intent.EXTRA_TEXT, text)
        if (subject != null) send.putExtra(Intent.EXTRA_SUBJECT, subject)
        val chooser =
            Intent.createChooser(send, null)
                // "Share to Adify" would offer to attach the link to an order (ADY-061).
                .putExtra(
                    Intent.EXTRA_EXCLUDE_COMPONENTS,
                    arrayOf(ComponentName(activity, MainActivity::class.java)),
                )
        activity.startActivity(chooser)
    }

    private companion object {
        const val CUSTOM_TABS_SESSION = "android.support.customtabs.extra.SESSION"
    }
}
