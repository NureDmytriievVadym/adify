import 'package:flutter/foundation.dart';

/// Pinged when chats change (a message is read, sent, or a chat is started)
/// so the conversation list reloads the next time it is visible.
///
/// It also brings pushed messages to the chat on screen (ADY-060).
class ChatsRefresh extends ChangeNotifier {
  void ping() => notifyListeners();

  final List<TakeMessage> _openChats = [];

  /// [take] is asked about every chat push that arrives in front or is tapped.
  void addOpenChat(TakeMessage take) => _openChats.add(take);

  void removeOpenChat(TakeMessage take) => _openChats.remove(take);

  /// A message was pushed for [chatId], or its notification was [tapped].
  /// Returns whether that chat is on screen and shows the message, so that no
  /// notification or navigation is needed.
  bool messageArrived(String chatId, {bool tapped = false}) =>
      _openChats.any((take) => take(chatId, tapped: tapped));
}

/// Returns `true` when the user is looking at [chatId], and loads it.
typedef TakeMessage = bool Function(String chatId, {required bool tapped});
