import 'package:material_ui/material_ui.dart';

import 'core/api/api_client.dart';
import 'core/auth/auth_controller.dart';
import 'core/config/app_config.dart';
import 'core/router/app_router.dart';
import 'core/theme/app_theme.dart';

class AdifyApp extends StatefulWidget {
  const AdifyApp({
    super.key,
    required this.config,
    required this.api,
    required this.auth,
  });

  final AppConfig config;
  final ApiClient api;
  final AuthController auth;

  @override
  State<AdifyApp> createState() => _AdifyAppState();
}

class _AdifyAppState extends State<AdifyApp> {
  late final router = buildRouter(
    auth: widget.auth,
    api: widget.api,
    config: widget.config,
  );

  @override
  void dispose() {
    router.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    return MaterialApp.router(
      title: 'Adify',
      debugShowCheckedModeBanner: false,
      theme: AppTheme.light(),
      darkTheme: AppTheme.dark(),
      themeMode: ThemeMode.system,
      routerConfig: router,
    );
  }
}
