import 'dart:typed_data';

import 'package:adify_mobile/core/api/api_exception.dart';
import 'package:adify_mobile/core/chats/chat.dart';
import 'package:adify_mobile/core/chats/chats_refresh.dart';
import 'package:adify_mobile/core/chats/chats_repository.dart';
import 'package:adify_mobile/core/theme/app_theme.dart';
import 'package:adify_mobile/features/chats/attachment_viewer_screen.dart';
import 'package:adify_mobile/features/chats/chat_screen.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';

import '../support/fakes.dart';

void main() {
  Widget harness(
    FakeChatsRepository repository, {
    PickAttachments? pickAttachments,
    OpenAttachment? openAttachment,
    ChatsRefresh? refresh,
  }) => MaterialApp(
    theme: AppTheme.light(),
    home: ChatScreen(
      chatId: 'chat-1',
      viewerId: 'me',
      repository: repository,
      refresh: refresh ?? ChatsRefresh(),
      pickAttachments:
          pickAttachments ??
          ({required int remaining}) async => const <OutgoingAttachment>[],
      openAttachment:
          openAttachment ??
          ({
            required String filename,
            required String contentType,
            required Uint8List bytes,
          }) async {},
    ),
  );

  testWidgets('renders the conversation and marks unread messages as read', (
    tester,
  ) async {
    final repository = FakeChatsRepository();
    final refresh = ChatsRefresh();
    var pings = 0;
    refresh.addListener(() => pings++);

    await tester.pumpWidget(harness(repository, refresh: refresh));
    await tester.pumpAndSettle();

    expect(find.text('Digital Daily'), findsOneWidget);
    expect(find.text('Banner on a technology blog'), findsOneWidget);
    expect(find.text('Hello there'), findsOneWidget);
    expect(find.text('Hi, is the banner still available?'), findsOneWidget);
    expect(repository.markedRead.single, ['msg-1']);
    expect(find.text('New'), findsNothing);
    expect(pings, 1);
  });

  testWidgets('sends a text message and clears the composer', (tester) async {
    final repository = FakeChatsRepository();
    await tester.pumpWidget(harness(repository));
    await tester.pumpAndSettle();

    await tester.enterText(
      find.byKey(const ValueKey('chat-input')),
      '  Sounds good  ',
    );
    await tester.pump();
    await tester.tap(find.byKey(const ValueKey('chat-send')));
    await tester.pumpAndSettle();

    expect(repository.sentTexts, ['Sounds good']);
    expect(find.text('Sounds good'), findsOneWidget);
    final field = tester.widget<TextField>(
      find.byKey(const ValueKey('chat-input')),
    );
    expect(field.controller!.text, isEmpty);
  });

  testWidgets('attaches a file and sends it with the message', (tester) async {
    final repository = FakeChatsRepository();
    await tester.pumpWidget(
      harness(
        repository,
        pickAttachments: ({required remaining}) async => [
          OutgoingAttachment(
            filename: 'brief.pdf',
            bytes: Uint8List.fromList([1, 2, 3]),
          ),
        ],
      ),
    );
    await tester.pumpAndSettle();

    await tester.tap(find.byKey(const ValueKey('chat-attach')));
    await tester.pumpAndSettle();
    expect(find.text('brief.pdf'), findsOneWidget);

    await tester.tap(find.byKey(const ValueKey('chat-send')));
    await tester.pumpAndSettle();

    expect(repository.sentFiles.single.single.filename, 'brief.pdf');
    expect(repository.sentTexts, isEmpty);
    expect(find.text('brief.pdf'), findsOneWidget);
  });

  testWidgets('rejects an empty picked file before uploading', (tester) async {
    final repository = FakeChatsRepository();
    await tester.pumpWidget(
      harness(
        repository,
        pickAttachments: ({required remaining}) async => [
          OutgoingAttachment(filename: 'empty.pdf', bytes: Uint8List(0)),
        ],
      ),
    );
    await tester.pumpAndSettle();

    await tester.tap(find.byKey(const ValueKey('chat-attach')));
    await tester.pumpAndSettle();

    expect(find.text('empty.pdf: this file is empty.'), findsOneWidget);
    expect(repository.sentFiles, isEmpty);
  });

  testWidgets('keeps the draft and shows the error when sending fails', (
    tester,
  ) async {
    final repository = FakeChatsRepository()..failSend = true;
    await tester.pumpWidget(harness(repository));
    await tester.pumpAndSettle();

    await tester.enterText(
      find.byKey(const ValueKey('chat-input')),
      'Will this send?',
    );
    await tester.pump();
    await tester.tap(find.byKey(const ValueKey('chat-send')));
    await tester.pumpAndSettle();

    expect(find.text('Your message could not be sent.'), findsOneWidget);
    final field = tester.widget<TextField>(
      find.byKey(const ValueKey('chat-input')),
    );
    expect(field.controller!.text, 'Will this send?');
  });

  testWidgets('tapping an image attachment opens the in-app viewer', (
    tester,
  ) async {
    final image = sampleChatAttachment(
      id: 'att-img',
      filename: 'photo.png',
      contentType: 'image/png',
      size: 68,
    );
    final repository = FakeChatsRepository(
      thread: ChatThread(
        chat: sampleChat(),
        messages: [
          sampleMessage(id: 'm-img', attachments: [image]),
        ],
      ),
    )..attachmentData = onePixelPng;

    await tester.pumpWidget(harness(repository));
    await tester.pumpAndSettle();

    await tester.tap(find.byKey(const ValueKey('attachment-att-img')));
    await tester.pumpAndSettle();

    expect(repository.fetchedAttachments, ['att-img']);
    expect(find.byType(AttachmentViewerScreen), findsOneWidget);
  });

  testWidgets('tapping a PDF hands the bytes to the system opener', (
    tester,
  ) async {
    String? openedName;
    String? openedType;
    final pdf = sampleChatAttachment(id: 'att-pdf');
    final repository = FakeChatsRepository(
      thread: ChatThread(
        chat: sampleChat(),
        messages: [
          sampleMessage(id: 'm-pdf', attachments: [pdf]),
        ],
      ),
    );

    await tester.pumpWidget(
      harness(
        repository,
        openAttachment:
            ({
              required String filename,
              required String contentType,
              required Uint8List bytes,
            }) async {
              openedName = filename;
              openedType = contentType;
            },
      ),
    );
    await tester.pumpAndSettle();

    await tester.tap(find.byKey(const ValueKey('attachment-att-pdf')));
    await tester.pumpAndSettle();

    expect(repository.fetchedAttachments, ['att-pdf']);
    expect(openedName, 'brief.pdf');
    expect(openedType, 'application/pdf');
  });

  testWidgets('shows a loading error with retry', (tester) async {
    final repository = FakeChatsRepository(
      error: const ApiException(message: 'Cannot reach the Adify server.'),
    );
    await tester.pumpWidget(harness(repository));
    await tester.pumpAndSettle();

    expect(find.text('This chat could not be loaded'), findsOneWidget);

    repository.error = null;
    await tester.tap(find.text('Try again'));
    await tester.pumpAndSettle();

    expect(find.text('Hello there'), findsOneWidget);
  });
}
