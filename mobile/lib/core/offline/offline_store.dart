import 'dart:io';

import 'package:path_provider/path_provider.dart';

/// Text documents kept on the device, addressed by a short key.
abstract interface class OfflineStore {
  Future<String?> read(String key);

  Future<void> write(String key, String value);

  Future<void> delete(String key);

  Future<List<String>> keys();

  Future<void> clear();
}

/// One file per document in the app's private storage.
///
/// The folder is excluded from Android backups in `res/xml/backup_rules.xml`
/// and `res/xml/data_extraction_rules.xml`; keep [folder] in step with them.
class FileOfflineStore implements OfflineStore {
  FileOfflineStore({this._directory = getApplicationSupportDirectory});

  static const String folder = 'offline';

  /// Raise it when older files can no longer be read. [clear] removes every
  /// version.
  static const String version = 'v1';

  static const String _extension = '.json';

  final Future<Directory> Function() _directory;

  @override
  Future<String?> read(String key) async {
    final file = await _file(key);
    if (file == null || !await file.exists()) return null;
    return file.readAsString();
  }

  @override
  Future<void> write(String key, String value) async {
    final file = await _file(key);
    if (file == null) return;
    await file.parent.create(recursive: true);
    // A rename replaces the old copy in one step, so a crash while writing
    // leaves the old copy readable.
    final draft = File('${file.path}.tmp');
    await draft.writeAsString(value, flush: true);
    await draft.rename(file.path);
  }

  @override
  Future<void> delete(String key) async {
    final file = await _file(key);
    if (file != null && await file.exists()) await file.delete();
  }

  @override
  Future<List<String>> keys() async {
    final directory = Directory('${(await _root()).path}/$version');
    if (!await directory.exists()) return const [];
    return [
      await for (final entry in directory.list())
        if (entry is File && entry.path.endsWith(_extension))
          entry.uri.pathSegments.last.replaceAll(_extension, ''),
    ];
  }

  @override
  Future<void> clear() async {
    final root = await _root();
    if (await root.exists()) await root.delete(recursive: true);
  }

  Future<Directory> _root() async =>
      Directory('${(await _directory()).path}/$folder');

  /// Keys can carry an ID from a deep link, so only plain names become paths.
  Future<File?> _file(String key) async {
    if (!RegExp(r'^[A-Za-z0-9_-]+$').hasMatch(key)) return null;
    return File('${(await _root()).path}/$version/$key$_extension');
  }
}
