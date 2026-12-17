import '../api/api_client.dart';
import '../api/api_exception.dart';
import '../offline/offline_cache.dart';
import 'order.dart';

/// The signed-in user's orders as customer or provider.
abstract interface class OrdersRepository {
  Future<List<Order>> myOrders();

  /// The active orders saved on the device, or `null` when there are none.
  Future<Saved<List<Order>>?> savedOrders();

  Future<Order> byId(String id);

  Future<Saved<Order>?> savedOrder(String id);
}

class ApiOrdersRepository implements OrdersRepository {
  ApiOrdersRepository({required this.api, this.offline});

  static const String _ordersKey = 'orders';
  static const String _orderPrefix = 'order-';

  final ApiClient api;
  final OfflineCache? offline;

  int get _session => offline?.session ?? 0;

  /// Saves the orders that have not ended. `GET /orders` returns them in full,
  /// so every one of them also opens offline.
  @override
  Future<List<Order>> myOrders() async {
    final session = _session;
    final response = await api.getJsonList('/orders');
    final items = response.whereType<Map<String, dynamic>>().toList();
    final orders = items.map(Order.fromJson).toList(growable: false);
    await offline?.write(session, _ordersKey, [
      for (final (index, order) in orders.indexed)
        if (!order.status.isEnded) items[index],
    ]);
    // The list is newer than any order opened before it.
    await offline?.retain(session, _orderPrefix, const {});
    return orders;
  }

  @override
  Future<Saved<List<Order>>?> savedOrders() async =>
      offline?.read(_ordersKey, _decodeOrders);

  @override
  Future<Order> byId(String id) async {
    final session = _session;
    final key = '$_orderPrefix$id';
    try {
      final json = await api.getJson('/orders/$id');
      final order = Order.fromJson(json);
      if (order.status.isEnded) {
        await _forget(session, id);
      } else {
        await offline?.write(session, key, json);
      }
      return order;
    } on ApiException catch (error) {
      if (error.isGone) await _forget(session, id);
      rethrow;
    }
  }

  @override
  Future<Saved<Order>?> savedOrder(String id) async {
    final opened = await offline?.read(
      '$_orderPrefix$id',
      (data) => Order.fromJson(data as Map<String, dynamic>),
    );
    if (opened != null) return opened;
    final list = await savedOrders();
    if (list == null) return null;
    for (final order in list.value) {
      if (order.id == id) return Saved(order, list.savedAt);
    }
    return null;
  }

  Future<void> _forget(int session, String id) async {
    await offline?.delete(session, '$_orderPrefix$id');
    await offline?.update(
      session,
      _ordersKey,
      (data) => data is List
          ? [
              for (final item in data)
                if (item is! Map || item['id'] != id) item,
            ]
          : data,
    );
  }
}

List<Order> _decodeOrders(Object? data) => (data as List<dynamic>)
    .whereType<Map<String, dynamic>>()
    .map(Order.fromJson)
    .toList(growable: false);
