import 'package:flutter/foundation.dart';

/// Pinged when chats change (a message is read, sent, or a chat is started)
/// so the conversation list reloads the next time it is visible.
class ChatsRefresh extends ChangeNotifier {
  void ping() => notifyListeners();
}
