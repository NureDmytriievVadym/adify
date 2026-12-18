import 'dart:async';
import 'dart:convert';

import 'offline_store.dart';

/// A value saved on the device and when the server last sent it.
class Saved<T> {
  const Saved(this.value, this.savedAt);

  final T value;
  final DateTime savedAt;
}

/// The signed-in account's offline copy: API responses exactly as they came,
/// each with the time it was saved.
///
/// The copy belongs to one account. It is deleted on sign-out, when the
/// session ends, and when another account signs in. Storage problems are never
/// errors for the caller: the app then works as if nothing had been saved.
class OfflineCache {
  OfflineCache(this._store, {this._now = DateTime.now});

  static const String _accountKey = 'account';

  final OfflineStore _store;
  final DateTime Function() _now;

  String? _accountId;
  int _session = 0;
  Future<void> _queue = Future<void>.value();

  /// Read this before a request and pass it to [write] and [update], so that an
  /// answer that arrives after sign-out is not saved for the next account.
  int get session => _session;

  /// Starts or continues saving for [account], an `/auth` account payload.
  Future<void> open(Map<String, dynamic> account) async {
    final id = account['id'];
    if (id is! String) return;
    if (_accountId != id) {
      _accountId = id;
      _session++;
      await _run(() async {
        final saved = await _read(_accountKey);
        final owner = saved?.value;
        if (owner is! Map || owner['id'] != id) await _store.clear();
      });
    }
    await write(_session, _accountKey, account);
  }

  /// The account whose copy is on the device, for a launch without a network.
  /// Its copy can be read from then on.
  Future<Map<String, dynamic>?> reopen() async {
    final saved = await _run(() => _read(_accountKey));
    final account = saved?.value;
    if (account is! Map<String, dynamic>) return null;
    final id = account['id'];
    if (id is! String) return null;
    if (_accountId != id) {
      _accountId = id;
      _session++;
    }
    return account;
  }

  Future<void> clear() async {
    _accountId = null;
    _session++;
    await _run(_store.clear);
  }

  Future<void> write(int session, String key, Object? data) async {
    if (!_accepts(session)) return;
    await _run(() => _write(key, data, _now()));
  }

  /// Changes a saved value in place. Its time stays, because the rest of the
  /// value is still as old as it was.
  Future<void> update(
    int session,
    String key,
    Object? Function(Object? data) change,
  ) async {
    if (!_accepts(session)) return;
    await _run(() async {
      final saved = await _read(key);
      if (saved != null) await _write(key, change(saved.value), saved.savedAt);
    });
  }

  /// The saved value decoded by [decode], or `null` when there is none. A copy
  /// that this version of the app cannot read is dropped.
  Future<Saved<T>?> read<T>(String key, T Function(Object? data) decode) async {
    if (_accountId == null) return null;
    return _run<Saved<T>?>(() async {
      final saved = await _read(key);
      if (saved == null) return null;
      try {
        return Saved(decode(saved.value), saved.savedAt);
      } catch (_) {
        await _store.delete(key);
        return null;
      }
    });
  }

  Future<void> delete(int session, String key) async {
    if (!_accepts(session)) return;
    await _run(() => _store.delete(key));
  }

  /// Deletes the values under [prefix] whose ID is not in [ids].
  Future<void> retain(int session, String prefix, Set<String> ids) async {
    if (!_accepts(session)) return;
    await _run(() async {
      for (final key in await _store.keys()) {
        if (key.startsWith(prefix) &&
            !ids.contains(key.substring(prefix.length))) {
          await _store.delete(key);
        }
      }
    });
  }

  bool _accepts(int session) => _accountId != null && session == _session;

  Future<Saved<Object?>?> _read(String key) async {
    final text = await _store.read(key);
    if (text == null) return null;
    try {
      final document = jsonDecode(text) as Map<String, dynamic>;
      return Saved(
        document['data'],
        DateTime.parse(document['saved_at'] as String),
      );
    } catch (_) {
      await _store.delete(key);
      return null;
    }
  }

  Future<void> _write(String key, Object? data, DateTime savedAt) =>
      _store.write(
        key,
        jsonEncode({
          'saved_at': savedAt.toUtc().toIso8601String(),
          'data': data,
        }),
      );

  /// One operation at a time, in call order: clearing on sign-out must come
  /// after the writes that were already under way.
  Future<T?> _run<T>(Future<T> Function() operation) {
    final result = _queue.then<T?>((_) async {
      try {
        return await operation();
      } catch (_) {
        // A full or broken storage only means there is no offline copy.
        return null;
      }
    });
    _queue = result;
    return result;
  }
}
