import 'package:flutter/services.dart';

import 'device_file.dart';

/// What another app shared into Adify.
class SharedContent {
  const SharedContent({this.files = const [], this.text, this.skipped = 0});

  final List<DeviceFile> files;
  final String? text;

  /// Shared files that could not be copied.
  final int skipped;
}

enum CameraProblem {
  /// The user declined the camera once; Android will ask again.
  denied,

  /// Android no longer asks; only the app settings can allow the camera.
  blocked,

  /// No camera app, or it returned no photo.
  unavailable,
}

class CameraException implements Exception {
  const CameraException(this.problem);

  final CameraProblem problem;
}

/// The camera and the share menu of the device (ADY-061).
abstract interface class DeviceFiles {
  /// The photo taken, or `null` when the user leaves the camera without one.
  /// Throws [CameraException].
  Future<DeviceFile?> takePhoto();

  /// The content waiting to be handled, returned once.
  Future<SharedContent?> takeShared();

  /// Called when there is something for [takeShared].
  set onShared(void Function()? listener);

  Future<void> openAppSettings();
}

/// Talks to `DeviceFiles.kt`.
class ChannelDeviceFiles implements DeviceFiles {
  ChannelDeviceFiles() {
    _channel.setMethodCallHandler((call) async {
      if (call.method == 'sharedReady') _onShared?.call();
    });
  }

  static const _channel = MethodChannel('app.adify.android/device_files');

  void Function()? _onShared;

  @override
  set onShared(void Function()? listener) => _onShared = listener;

  @override
  Future<DeviceFile?> takePhoto() async {
    try {
      final photo = await _channel.invokeMapMethod<Object?, Object?>(
        'takePhoto',
      );
      return photo == null ? null : DeviceFile.fromMap(photo);
    } on PlatformException catch (error) {
      throw CameraException(switch (error.code) {
        'camera_denied' => CameraProblem.denied,
        'camera_blocked' => CameraProblem.blocked,
        _ => CameraProblem.unavailable,
      });
    }
  }

  @override
  Future<SharedContent?> takeShared() async {
    final shared = await _channel.invokeMapMethod<Object?, Object?>(
      'takeShared',
    );
    if (shared == null) return null;
    final files = shared['files'];
    return SharedContent(
      files: [
        if (files is List)
          for (final file in files.whereType<Map<Object?, Object?>>())
            DeviceFile.fromMap(file),
      ],
      text: shared['text'] as String?,
      skipped: shared['skipped'] as int? ?? 0,
    );
  }

  @override
  Future<void> openAppSettings() =>
      _channel.invokeMethod<void>('openAppSettings');
}
