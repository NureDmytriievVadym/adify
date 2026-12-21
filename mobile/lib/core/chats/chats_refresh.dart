import 'package:flutter/foundation.dart';

/// Pinged when chats change (a message is read, sent, or a chat is started)
/// so the conversation list reloads the next time it is visible.
///
/// It also brings pushed messages to the chat on screen (ADY-060).
class ChatsRefresh extends ChangeNotifier {
  void ping() => notifyListeners();

  final List<bool Function(String chatId)> _openChats = [];

  /// [take] is asked about every message pushed while Adify is in front. It
  /// returns `true` when the user is looking at that chat, and loads it.
  void addOpenChat(bool Function(String chatId) take) => _openChats.add(take);

  void removeOpenChat(bool Function(String chatId) take) =>
      _openChats.remove(take);

  /// A message was pushed for [chatId]. Returns whether the chat is on screen
  /// and shows it, so that no notification is needed.
  bool messageArrived(String chatId) => _openChats.any((take) => take(chatId));
}
