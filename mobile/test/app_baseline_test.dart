import 'dart:io';

import 'package:adify_mobile/core/offline/offline_store.dart';
import 'package:flutter_test/flutter_test.dart';

/// Guard rails for T1: this client must stay native.
///
/// UI-001 and UI-007 require a native Flutter application, not a web view, and
/// NFR-PORT-002 sets Android 9 (API 28) as the floor. These checks fail loudly
/// if someone weakens either promise.
void main() {
  late String pubspec;
  late String gradle;
  late String manifest;

  setUpAll(() {
    pubspec = File('pubspec.yaml').readAsStringSync();
    gradle = File('android/app/build.gradle.kts').readAsStringSync();
    manifest = File('android/app/src/main/AndroidManifest.xml')
        .readAsStringSync();
  });

  test('has no WebView package in the dependency graph', () {
    final forbidden = RegExp(
      r'^\s*(webview_flutter|flutter_inappwebview|flutter_webview_plugin|webviewx)\s*:',
      multiLine: true,
    );
    expect(pubspec, isNot(matches(forbidden)));
  });

  test('supports Android 9 (API level 28) and above', () {
    expect(gradle, contains('minSdk = 28'));
  });

  test('ships as app.adify.android with internet access', () {
    expect(gradle, contains('applicationId = "app.adify.android"'));
    expect(manifest, contains('android.permission.INTERNET'));
  });

  test('leaves offline copies of chats and orders out of backups', () {
    const excluded =
        '<exclude domain="file" path="${FileOfflineStore.folder}/"/>';
    String rules(String name) =>
        File('android/app/src/main/res/xml/$name.xml').readAsStringSync();

    expect(manifest, contains('@xml/backup_rules'));
    expect(manifest, contains('@xml/data_extraction_rules'));
    expect(rules('backup_rules'), contains(excluded));
    expect(excluded.allMatches(rules('data_extraction_rules')), hasLength(2));
  });

  test('is in the share menu and can open the camera (ADY-061)', () {
    expect(manifest, contains('android:label="Share to Adify"'));
    expect(manifest, contains('android.intent.action.SEND"'));
    expect(manifest, contains('android.intent.action.SEND_MULTIPLE"'));
    expect(manifest, contains('android.permission.CAMERA'));
    // A second instance would rotate the refresh token of the first one.
    expect(manifest, contains('android:launchMode="singleTask"'));
  });

  test('verifies App Links for the configured host (ADY-063)', () {
    final filter = RegExp(
      r'<intent-filter android:autoVerify="true">(.*?)</intent-filter>',
      dotAll: true,
    ).firstMatch(manifest)?.group(1);
    expect(filter, isNotNull);
    expect(filter, contains('android.intent.action.VIEW"'));
    expect(filter, contains('android.intent.category.BROWSABLE"'));
    expect(filter, contains('android:scheme="https"'));
    expect(filter, isNot(contains('android:scheme="http"')));
    expect(filter, contains(r'android:host="${adifyLinkHost}"'));
    for (final prefix in ['/listings/', '/orders/', '/chats/']) {
      expect(filter, contains('android:pathPrefix="$prefix"'));
    }
    // No domain is fixed: the host comes from the build, with a harmless default.
    expect(gradle, contains('manifestPlaceholders["adifyLinkHost"]'));
    expect(gradle, contains('ADIFY_LINK_HOST'));
    // It follows ADIFY_WEB_BASE_URL, and a different ADIFY_LINK_HOST fails.
    expect(gradle, contains('findProperty("dart-defines")'));
    expect(gradle, contains('dartDefines["ADIFY_WEB_BASE_URL"]'));
    expect(gradle, contains('throw GradleException('));
  });
}
