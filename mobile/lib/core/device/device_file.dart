import 'dart:io';

import 'package:http/http.dart' as http;

import '../api/api_exception.dart';

/// A photo or a shared file, copied into the app's cache and ready to upload.
class DeviceFile {
  const DeviceFile({
    required this.path,
    required this.name,
    required this.size,
  });

  factory DeviceFile.fromMap(Map<Object?, Object?> map) => DeviceFile(
    path: map['path'] as String,
    name: map['name'] as String,
    size: map['size'] as int,
  );

  final String path;
  final String name;
  final int size;

  /// A new part for each attempt: a part can be sent only once.
  Future<http.MultipartFile> toPart(String field) async {
    try {
      return await http.MultipartFile.fromPath(field, path, filename: name);
    } on FileSystemException {
      throw ApiException(
        message: '$name is no longer on this device. Add it again.',
      );
    }
  }

  /// Removes the cached copy; the original in the other app is not touched.
  void delete() {
    try {
      File(path).deleteSync();
    } on FileSystemException {
      // Already gone; the cache is also cleared when the app starts.
    }
  }
}
