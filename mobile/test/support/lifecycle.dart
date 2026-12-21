import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';

/// The user goes to the home screen or another app.
void leaveApp(WidgetTester tester) => const [
  AppLifecycleState.inactive,
  AppLifecycleState.hidden,
  AppLifecycleState.paused,
].forEach(tester.binding.handleAppLifecycleStateChanged);

/// Adify comes back to the front.
void returnToApp(WidgetTester tester) => const [
  AppLifecycleState.hidden,
  AppLifecycleState.inactive,
  AppLifecycleState.resumed,
].forEach(tester.binding.handleAppLifecycleStateChanged);
