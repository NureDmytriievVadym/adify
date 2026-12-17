import 'dart:io';
import 'dart:typed_data';

import 'package:file_picker/file_picker.dart';
import 'package:open_filex/open_filex.dart';
import 'package:path_provider/path_provider.dart';

import '../../core/chats/chats_repository.dart';

/// Picks JPG, PNG, or PDF files for a chat message (FR-029: at most five,
/// 10 MB each). Returns an empty list when the user cancels.
Future<List<OutgoingAttachment>> pickChatAttachments({
  required int remaining,
}) async {
  if (remaining <= 0) return const [];
  final picked = await FilePicker.pickFiles(
    dialogTitle: 'Attach files',
    type: FileType.custom,
    allowedExtensions: const ['jpg', 'jpeg', 'png', 'pdf'],
  );
  final result = <OutgoingAttachment>[];
  for (final file in picked) {
    if (result.length >= remaining) break;
    result.add(
      OutgoingAttachment(filename: file.name, bytes: await file.readAsBytes()),
    );
  }
  return result;
}

/// Writes a non-image attachment to the cache and hands it to a system app.
Future<void> openDownloadedAttachment({
  required String filename,
  required String contentType,
  required Uint8List bytes,
}) async {
  final directory = await getTemporaryDirectory();
  final safeName = filename.replaceAll(RegExp(r'[\\/:*?"<>|]'), '_');
  final file = File('${directory.path}/$safeName');
  await file.writeAsBytes(bytes, flush: true);
  await OpenFilex.open(file.path);
}
