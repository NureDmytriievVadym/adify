import 'package:adify_mobile/core/device/device_files.dart';
import 'package:adify_mobile/core/device/incoming_share.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';

import '../support/fakes.dart';

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  const channel = MethodChannel('app.adify.android/device_files');
  final messenger =
      TestDefaultBinaryMessengerBinding.instance.defaultBinaryMessenger;

  void answer(Object? Function(String method) handler) {
    messenger.setMockMethodCallHandler(
      channel,
      (call) async => handler(call.method),
    );
    addTearDown(() => messenger.setMockMethodCallHandler(channel, null));
  }

  group('ChannelDeviceFiles', () {
    test('returns the photo, or null when the camera was left', () async {
      Object? photo = {'path': '/cache/1', 'name': 'photo.jpg', 'size': 12};
      answer((_) => photo);
      final device = ChannelDeviceFiles();

      final taken = await device.takePhoto();
      expect(taken?.path, '/cache/1');
      expect(taken?.name, 'photo.jpg');
      expect(taken?.size, 12);

      photo = null;
      expect(await device.takePhoto(), isNull);
    });

    for (final (code, problem) in [
      ('camera_denied', CameraProblem.denied),
      ('camera_blocked', CameraProblem.blocked),
      ('camera_unavailable', CameraProblem.unavailable),
    ]) {
      test('$code becomes $problem', () async {
        answer((_) => throw PlatformException(code: code));

        await expectLater(
          ChannelDeviceFiles().takePhoto(),
          throwsA(
            isA<CameraException>().having(
              (error) => error.problem,
              'problem',
              problem,
            ),
          ),
        );
      });
    }

    test('reads shared files, text, and the number left out', () async {
      answer(
        (_) => {
          'files': [
            {'path': '/cache/1', 'name': 'a.png', 'size': 1},
            {'path': '/cache/2', 'name': 'b.png', 'size': 2},
          ],
          'text': 'Published today',
          'skipped': 3,
        },
      );

      final shared = await ChannelDeviceFiles().takeShared();

      expect(shared?.files.map((file) => file.name), ['a.png', 'b.png']);
      expect(shared?.text, 'Published today');
      expect(shared?.skipped, 3);
    });

    test('sharedReady from Android reaches the listener', () async {
      var calls = 0;
      ChannelDeviceFiles().onShared = () => calls++;

      await messenger.handlePlatformMessage(
        channel.name,
        channel.codec.encodeMethodCall(const MethodCall('sharedReady')),
        (_) {},
      );

      expect(calls, 1);
    });
  });

  group('IncomingShare', () {
    test('collects content that arrived before it listened', () async {
      final device = FakeDeviceFiles()
        ..shared = SharedContent(files: [sampleDeviceFile()]);
      final incoming = IncomingShare(device);

      await incoming.receive();

      expect(incoming.content?.files.single.name, 'screenshot.png');
    });

    test('a later share replaces the first; discard ends it', () async {
      final device = FakeDeviceFiles();
      final incoming = IncomingShare(device);
      var notified = 0;
      incoming.addListener(() => notified++);

      device.share(const SharedContent(text: 'first'));
      await pumpEventQueue();
      device.share(const SharedContent(text: 'second'));
      await pumpEventQueue();
      expect(incoming.content?.text, 'second');

      incoming.discard();
      incoming.discard();
      expect(incoming.content, isNull);
      expect(notified, 3);
    });
  });
}
