import 'package:flutter/foundation.dart';

import 'device_files.dart';

/// Holds shared content until it is attached or discarded.
///
/// It outlives the screens on purpose: a signed-out user signs in first, and
/// the router then opens the share screen with the content still here.
class IncomingShare extends ChangeNotifier {
  IncomingShare(this._device) {
    _device.onShared = receive;
  }

  final DeviceFiles _device;

  SharedContent? _content;

  SharedContent? get content => _content;

  /// Collects waiting content. Also called at launch, because a share that
  /// started the app may have been announced before anyone listened.
  Future<void> receive() async {
    final next = await _device.takeShared();
    if (next == null) return;
    _deleteFiles();
    _content = next;
    notifyListeners();
  }

  /// Ends the share and removes the cached copies.
  void discard() {
    if (_content == null) return;
    _deleteFiles();
    _content = null;
    notifyListeners();
  }

  void _deleteFiles() {
    for (final file in _content?.files ?? const []) {
      file.delete();
    }
  }

  @override
  void dispose() {
    _device.onShared = null;
    super.dispose();
  }
}
