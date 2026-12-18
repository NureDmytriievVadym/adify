import 'dart:convert';
import 'dart:io';

import 'package:adify_mobile/core/api/api_client.dart';
import 'package:adify_mobile/core/api/api_exception.dart';
import 'package:adify_mobile/core/device/device_file.dart';
import 'package:adify_mobile/core/orders/orders_repository.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';

import 'orders_repository_test.dart' show orderJson;

/// ADY-061 against the multipart contract of the evidence (ADY-022) and
/// creative (ADY-055) endpoints.
void main() {
  const utf8Json = {'content-type': 'application/json; charset=utf-8'};

  late Directory folder;
  late DeviceFile photo;

  setUp(() {
    folder = Directory.systemTemp.createTempSync('adify-test');
    final file = File('${folder.path}/1')..writeAsStringSync('photo-bytes');
    photo = DeviceFile(path: file.path, name: 'photo.jpg', size: 11);
  });

  tearDown(() => folder.deleteSync(recursive: true));

  ApiOrdersRepository repositoryFor(
    Future<http.Response> Function(http.Request request) handler,
  ) => ApiOrdersRepository(
    api: ApiClient(
      baseUrl: Uri.parse('http://api.test/api/v1'),
      httpClient: MockClient(handler),
    ),
  );

  Map<String, dynamic> orderWithAttachments() => {
    ...orderJson(),
    'evidence': [
      {
        'id': 'evidence-1',
        'author': {
          'id': 'them',
          'display_name': 'Digital Daily',
          'public_slug': null,
          'role': 'provider',
        },
        'note': null,
        'files': [
          {
            'id': 'file-1',
            'filename': 'photo.jpg',
            'content_type': 'image/jpeg',
            'size': 11,
            'url': '/api/v1/orders/order-1/evidence/evidence-1/files/file-1',
            'created_at': '2026-12-03T12:00:00Z',
          },
        ],
        'created_at': '2026-12-03T12:00:00Z',
      },
    ],
    'creatives': [
      {
        'id': 'creative-1',
        'version': 1,
        'text': null,
        'filename': 'banner.png',
        'size': 900,
        'created_at': '2026-12-01T12:00:00Z',
      },
    ],
    'creative_upload_allowed': true,
  };

  test('evidence goes as the form fields "note" and "files"', () async {
    late http.Request seen;
    final repository = repositoryFor((request) async {
      seen = request;
      return http.Response(
        jsonEncode(orderWithAttachments()),
        201,
        headers: utf8Json,
      );
    });

    final order = await repository.addEvidence(
      'order-1',
      note: 'Published',
      files: [photo],
    );

    final body = utf8.decode(seen.bodyBytes);
    expect(seen.method, 'POST');
    expect(seen.url.path, '/api/v1/orders/order-1/evidence');
    expect(body, contains('name="note"'));
    expect(body, contains('Published'));
    expect(body, contains('name="files"; filename="photo.jpg"'));
    expect(body, contains('photo-bytes'));
    expect(order.evidence.single.author.displayName, 'Digital Daily');
    expect(order.evidence.single.files.single.filename, 'photo.jpg');
    expect(order.creatives.single.filename, 'banner.png');
    expect(order.creativeUploadAllowed, isTrue);
  });

  test('a creative goes as "file" and "text" and brings its report', () async {
    late http.Request seen;
    final repository = repositoryFor((request) async {
      seen = request;
      return http.Response(
        jsonEncode({
          'accepted': false,
          'report': [
            {
              'name': 'dimensions',
              'label': 'Dimensions',
              'passed': false,
              'actual': '100 × 100 px',
              'allowed': '728 × 90 px',
            },
          ],
          'order': orderJson(),
        }),
        200,
        headers: utf8Json,
      );
    });

    final upload = await repository.uploadCreative(
      'order-1',
      file: photo,
      text: 'Caption',
    );

    final body = utf8.decode(seen.bodyBytes);
    expect(seen.url.path, '/api/v1/orders/order-1/creatives');
    expect(body, contains('name="file"; filename="photo.jpg"'));
    expect(body, contains('name="text"'));
    expect(upload.accepted, isFalse);
    expect(upload.report.single.label, 'Dimensions');
    expect(upload.report.single.allowed, '728 × 90 px');
  });

  test('an infected file surfaces the scanner message', () async {
    final repository = repositoryFor(
      (_) async => http.Response(
        '{"detail":[{"loc":["body"],"msg":"photo.jpg: rejected by the malware scan (Eicar).","type":"malware_detected"}]}',
        422,
      ),
    );

    await expectLater(
      repository.addEvidence('order-1', files: [photo]),
      throwsA(
        isA<ApiException>()
            .having((e) => e.message, 'message', contains('malware scan'))
            .having((e) => e.canRetry, 'canRetry', isFalse),
      ),
    );
  });

  test('no network is an error that can be retried', () async {
    final repository = repositoryFor(
      (_) async => throw const SocketException('offline'),
    );

    await expectLater(
      repository.addEvidence('order-1', files: [photo]),
      throwsA(
        isA<ApiException>()
            .having((e) => e.message, 'message', contains('connection'))
            .having((e) => e.canRetry, 'canRetry', isTrue),
      ),
    );
  });

  test('a file that left the cache is named and nothing is sent', () async {
    var requests = 0;
    final repository = repositoryFor((_) async {
      requests++;
      return http.Response('{}', 200);
    });
    photo.delete();

    await expectLater(
      repository.addEvidence('order-1', files: [photo]),
      throwsA(
        isA<ApiException>().having(
          (e) => e.message,
          'message',
          contains('photo.jpg is no longer on this device'),
        ),
      ),
    );
    expect(requests, 0);
  });

  test('an upload that stalls ends with a timeout', () async {
    final api = ApiClient(
      baseUrl: Uri.parse('http://api.test/api/v1'),
      httpClient: MockClient((_) async {
        await Future<void>.delayed(const Duration(milliseconds: 200));
        return http.Response('{}', 200);
      }),
    );

    await expectLater(
      api.postMultipart(
        '/orders/order-1/evidence',
        uploadTimeout: const Duration(milliseconds: 20),
      ),
      throwsA(
        isA<ApiException>().having(
          (e) => e.message,
          'message',
          contains('did not respond in time'),
        ),
      ),
    );
  });
}
