import 'package:adify_mobile/core/api/api_exception.dart';
import 'package:adify_mobile/core/theme/app_theme.dart';
import 'package:adify_mobile/features/auth/sign_in_screen.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';

void main() {
  Widget harness(SignInCallback onSubmit, {String? notice}) => MaterialApp(
    theme: AppTheme.light(),
    home: SignInScreen(onSubmit: onSubmit, notice: notice),
  );

  testWidgets('validates the form before calling the server', (tester) async {
    var calls = 0;
    await tester.pumpWidget(
      harness(({required email, required password}) async => calls++),
    );

    await tester.tap(find.byKey(const ValueKey('sign-in-submit')));
    await tester.pump();

    expect(calls, 0);
    expect(find.text('Enter your email.'), findsOneWidget);
    expect(find.text('Enter your password.'), findsOneWidget);
  });

  testWidgets('submits trimmed credentials and shows the API error', (
    tester,
  ) async {
    String? seenEmail;
    await tester.pumpWidget(
      harness(({required email, required password}) async {
        seenEmail = email;
        throw const ApiException(message: 'Invalid email or password.');
      }),
    );

    await tester.enterText(
      find.byKey(const ValueKey('sign-in-email')),
      '  olena@example.com ',
    );
    await tester.enterText(
      find.byKey(const ValueKey('sign-in-password')),
      'secret123',
    );
    await tester.tap(find.byKey(const ValueKey('sign-in-submit')));
    await tester.pumpAndSettle();

    expect(seenEmail, 'olena@example.com');
    expect(find.text('Invalid email or password.'), findsOneWidget);
    expect(
      tester
          .widget<FilledButton>(find.byKey(const ValueKey('sign-in-submit')))
          .onPressed,
      isNotNull,
    );
  });

  testWidgets('shows the session-restore notice', (tester) async {
    await tester.pumpWidget(
      harness(
        ({required email, required password}) async {},
        notice: 'Cannot reach the Adify server. Check your connection.',
      ),
    );

    expect(
      find.text('Cannot reach the Adify server. Check your connection.'),
      findsOneWidget,
    );
  });
}
