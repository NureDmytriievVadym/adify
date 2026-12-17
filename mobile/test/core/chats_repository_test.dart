import 'dart:convert';
import 'dart:typed_data';

import 'package:adify_mobile/core/api/api_client.dart';
import 'package:adify_mobile/core/api/api_exception.dart';
import 'package:adify_mobile/core/chats/chats_repository.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';

Map<String, dynamic> _chatJson({
  String id = 'chat-1',
  bool withListing = true,
}) => {
  'id': id,
  if (withListing)
    'listing': {
      'id': 'listing-1',
      'owner_id': 'them',
      'title': 'Banner on a technology blog',
      'type': 'offer',
      'status': 'active',
    },
  'counterpart': {
    'id': 'them',
    'display_name': 'Digital Daily',
    'public_slug': null,
    'role': 'provider',
  },
  'created_at': '2026-12-01T10:00:00Z',
};

Map<String, dynamic> _messageJson({
  String id = 'msg-1',
  bool unread = false,
  bool withAttachment = true,
}) => {
  'id': id,
  'author_id': 'them',
  'text': 'Hello there',
  'created_at': '2026-12-01T10:30:00Z',
  'unread': unread,
  'attachments': [
    if (withAttachment)
      {
        'id': 'att-1',
        'filename': 'brief.pdf',
        'content_type': 'application/pdf',
        'size': 2048,
      },
  ],
};

void main() {
  ApiChatsRepository repositoryFor(MockClient mock) => ApiChatsRepository(
    api: ApiClient(
      baseUrl: Uri.parse('http://api.test/api/v1'),
      httpClient: mock,
    ),
  );

  test('chats parses conversations and tolerates a missing listing', () async {
    late Uri seen;
    final repository = repositoryFor(
      MockClient((request) async {
        seen = request.url;
        return http.Response(
          jsonEncode([
            _chatJson(),
            _chatJson(id: 'chat-2', withListing: false),
          ]),
          200,
        );
      }),
    );

    final chats = await repository.chats();

    expect(seen.path, '/api/v1/chats');
    expect(chats.length, 2);
    expect(chats.first.counterpart.displayName, 'Digital Daily');
    expect(chats.first.listing?.title, 'Banner on a technology blog');
    expect(chats.first.listing?.ownerId, 'them');
    expect(chats.last.listing, isNull);
  });

  test('unread summary parses per-chat counts', () async {
    final repository = repositoryFor(
      MockClient(
        (_) async =>
            http.Response('{"count":3,"by_chat":{"chat-1":2,"chat-2":1}}', 200),
      ),
    );

    final summary = await repository.unreadSummary();

    expect(summary.count, 3);
    expect(summary.forChat('chat-1'), 2);
    expect(summary.forChat('missing'), 0);
  });

  test(
    'thread parses the chat, messages, unread flag, and attachments',
    () async {
      late Uri seen;
      final repository = repositoryFor(
        MockClient((request) async {
          seen = request.url;
          return http.Response(
            jsonEncode({
              ..._chatJson(),
              'messages': [_messageJson(unread: true)],
            }),
            200,
          );
        }),
      );

      final thread = await repository.thread('chat-1');

      expect(seen.path, '/api/v1/chats/chat-1');
      expect(thread.chat.id, 'chat-1');
      expect(thread.messages.single.unread, isTrue);
      expect(thread.messages.single.attachments.single.filename, 'brief.pdf');
    },
  );

  test('sendText posts the text and returns the stored message', () async {
    late http.Request seen;
    final repository = repositoryFor(
      MockClient((request) async {
        seen = request;
        return http.Response(
          jsonEncode(_messageJson(id: 'new-1', withAttachment: false)),
          201,
        );
      }),
    );

    final message = await repository.sendText('chat-1', 'Sounds good');

    expect(seen.method, 'POST');
    expect(seen.url.path, '/api/v1/chats/chat-1/messages');
    expect(jsonDecode(seen.body), {'text': 'Sounds good'});
    expect(message.id, 'new-1');
  });

  test('sendWithAttachments posts multipart files and text', () async {
    late http.Request seen;
    final repository = repositoryFor(
      MockClient((request) async {
        seen = request;
        return http.Response(
          jsonEncode(_messageJson(id: 'new-2', withAttachment: true)),
          201,
        );
      }),
    );

    final message = await repository.sendWithAttachments(
      'chat-1',
      text: 'Draw up the banner',
      files: [
        OutgoingAttachment(
          filename: 'brief.pdf',
          bytes: Uint8List.fromList(utf8.encode('%PDF-1.4')),
        ),
      ],
    );

    expect(seen.method, 'POST');
    expect(seen.url.path, '/api/v1/chats/chat-1/messages/with-attachments');
    expect(seen.headers['content-type'], startsWith('multipart/form-data'));
    final body = utf8.decode(seen.bodyBytes, allowMalformed: true);
    expect(body, contains('name="files"'));
    expect(body, contains('filename="brief.pdf"'));
    expect(body, contains('name="text"'));
    expect(body, contains('Draw up the banner'));
    expect(message.attachments.single.id, 'att-1');
  });

  test('markRead posts the message ids', () async {
    late http.Request seen;
    final repository = repositoryFor(
      MockClient((request) async {
        seen = request;
        return http.Response('', 204);
      }),
    );

    await repository.markRead('chat-1', ['m1', 'm2']);

    expect(seen.method, 'POST');
    expect(seen.url.path, '/api/v1/chats/chat-1/read');
    expect(jsonDecode(seen.body), {
      'message_ids': ['m1', 'm2'],
    });
  });

  test('attachmentBytes downloads with auth and returns raw bytes', () async {
    late http.Request seen;
    final repositoryForTest = ApiChatsRepository(
      api: ApiClient(
        baseUrl: Uri.parse('http://api.test/api/v1'),
        httpClient: MockClient((request) async {
          seen = request;
          return http.Response.bytes([1, 2, 3, 4], 200);
        }),
      )..accessTokenProvider = () async => 'access-1',
    );

    final bytes = await repositoryForTest.attachmentBytes('chat-1', 'att-1');

    expect(seen.url.path, '/api/v1/chats/chat-1/attachments/att-1');
    expect(seen.headers['authorization'], 'Bearer access-1');
    expect(bytes, [1, 2, 3, 4]);
  });

  test('a missing attachment surfaces the API message', () async {
    final repository = repositoryFor(
      MockClient(
        (_) async => http.Response(
          '{"detail":[{"loc":["path"],"msg":"This file could not be found.","type":"attachment_not_found"}]}',
          404,
        ),
      ),
    );

    await expectLater(
      repository.attachmentBytes('chat-1', 'missing'),
      throwsA(
        isA<ApiException>().having(
          (error) => error.message,
          'message',
          'This file could not be found.',
        ),
      ),
    );
  });

  test('startChat posts to the listing and parses the chat', () async {
    late http.Request seen;
    final repository = repositoryFor(
      MockClient((request) async {
        seen = request;
        return http.Response(jsonEncode(_chatJson()), 201);
      }),
    );

    final chat = await repository.startChat('listing-1');

    expect(seen.method, 'POST');
    expect(seen.url.path, '/api/v1/listings/listing-1/chats');
    expect(chat.id, 'chat-1');
  });
}
