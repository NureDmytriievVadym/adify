package app.adify.android

import androidx.core.content.FileProvider

/** Lets the camera app write its photo into Adify's cache. A class of its own, so that it
 *  cannot clash with the provider of a plugin when the manifests are merged. */
class DeviceFileProvider : FileProvider()
