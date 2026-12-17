import 'package:material_ui/material_ui.dart';

import '../../core/api/api_exception.dart';
import '../../core/device/device_file.dart';
import '../../core/device/device_files.dart';
import '../../core/format.dart';
import '../../core/orders/order.dart';
import '../../core/widgets/problem_text.dart';

/// The evidence of an order and the progress of a photo being added (ADY-061).
class OrderEvidenceSection extends StatelessWidget {
  const OrderEvidenceSection({
    super.key,
    required this.evidence,
    required this.photo,
    required this.uploadError,
    required this.cameraProblem,
    required this.onAddPhoto,
    required this.onRetry,
    required this.onDiscard,
    required this.onOpenSettings,
  });

  final List<OrderEvidence> evidence;

  /// The photo being uploaded, or waiting after [uploadError].
  final DeviceFile? photo;
  final ApiException? uploadError;
  final CameraProblem? cameraProblem;

  /// `null` when evidence cannot be added to this order now.
  final VoidCallback? onAddPhoto;
  final VoidCallback onRetry;
  final VoidCallback onDiscard;
  final VoidCallback onOpenSettings;

  Future<void> _choose(BuildContext context) async {
    final camera = await showModalBottomSheet<bool>(
      context: context,
      showDragHandle: true,
      builder: (context) => SafeArea(
        child: SingleChildScrollView(
          child: Column(
            mainAxisSize: MainAxisSize.min,
            children: [
              ListTile(
                key: const ValueKey('evidence-camera'),
                leading: const Icon(Icons.photo_camera_outlined),
                title: const Text('Camera'),
                subtitle: const Text('Take a photo and upload it'),
                onTap: () => Navigator.of(context).pop(true),
              ),
              const ListTile(
                leading: Icon(Icons.share_outlined),
                title: Text('From another app'),
                subtitle: Text(
                  'Open the screenshot or file there, tap Share, and choose '
                  'Share to Adify.',
                ),
              ),
            ],
          ),
        ),
      ),
    );
    if (camera == true) onAddPhoto?.call();
  }

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final scheme = theme.colorScheme;
    final hint = theme.textTheme.bodySmall?.copyWith(
      color: scheme.onSurfaceVariant,
    );
    final photo = this.photo;
    final uploadError = this.uploadError;
    final cameraProblem = this.cameraProblem;

    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        Text(
          'Evidence',
          style: theme.textTheme.titleSmall?.copyWith(
            fontWeight: FontWeight.w600,
          ),
        ),
        const SizedBox(height: 10),
        if (evidence.isEmpty)
          Text('No evidence has been added yet.', style: hint)
        else
          Card(
            child: Padding(
              padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 4),
              child: Column(
                children: [
                  for (final (index, entry) in evidence.indexed) ...[
                    if (index > 0) const Divider(height: 1),
                    _EvidenceTile(entry: entry),
                  ],
                ],
              ),
            ),
          ),
        if (photo != null) ...[
          const SizedBox(height: 12),
          if (uploadError == null)
            Semantics(
              liveRegion: true,
              child: Row(
                key: const ValueKey('evidence-uploading'),
                children: [
                  const SizedBox.square(
                    dimension: 18,
                    child: CircularProgressIndicator(strokeWidth: 2),
                  ),
                  const SizedBox(width: 12),
                  Expanded(
                    child: Text('Uploading and scanning ${photo.name}…'),
                  ),
                ],
              ),
            )
          else ...[
            ProblemText(uploadError.message),
            Wrap(
              spacing: 8,
              children: [
                if (uploadError.canRetry)
                  FilledButton(
                    onPressed: onRetry,
                    child: const Text('Try again'),
                  ),
                TextButton(
                  onPressed: onDiscard,
                  child: const Text('Discard photo'),
                ),
              ],
            ),
          ],
        ],
        if (cameraProblem != null) ...[
          const SizedBox(height: 12),
          ProblemText(switch (cameraProblem) {
            CameraProblem.denied =>
              'Adify needs the camera to take a photo. Try again and allow '
                  'it, or share a photo from your gallery.',
            CameraProblem.blocked =>
              'The camera is turned off for Adify. Allow it in the app '
                  'settings, or share a photo from your gallery.',
            CameraProblem.unavailable =>
              'The camera did not return a photo. Take it in your camera '
                  'app and share it to Adify.',
          }),
          if (cameraProblem == CameraProblem.blocked)
            Align(
              alignment: AlignmentDirectional.centerStart,
              child: TextButton(
                onPressed: onOpenSettings,
                child: const Text('Open settings'),
              ),
            ),
        ],
        if (onAddPhoto != null && photo == null) ...[
          const SizedBox(height: 12),
          OutlinedButton.icon(
            key: const ValueKey('add-evidence'),
            onPressed: () => _choose(context),
            icon: const Icon(Icons.add_a_photo_outlined),
            label: const Text('Add evidence'),
          ),
        ],
      ],
    );
  }
}

class _EvidenceTile extends StatelessWidget {
  const _EvidenceTile({required this.entry});

  final OrderEvidence entry;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final note = entry.note;
    return Padding(
      padding: const EdgeInsets.symmetric(vertical: 10),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Text(
            '${entry.author.displayName} · '
            '${formatDay(entry.createdAt.toLocal())}, '
            '${formatTime(entry.createdAt)}',
            style: theme.textTheme.bodySmall?.copyWith(
              color: theme.colorScheme.onSurfaceVariant,
            ),
          ),
          if (note != null) Text(note),
          for (final file in entry.files)
            Text(
              '${file.filename} · ${formatSize(file.size)}',
              style: theme.textTheme.bodyMedium?.copyWith(
                fontWeight: FontWeight.w600,
              ),
            ),
        ],
      ),
    );
  }
}
