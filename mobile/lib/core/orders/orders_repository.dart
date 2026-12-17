import '../api/api_client.dart';
import '../api/api_exception.dart';
import '../device/device_file.dart';
import '../offline/offline_cache.dart';
import 'order.dart';

/// The signed-in user's orders as customer or provider.
abstract interface class OrdersRepository {
  Future<List<Order>> myOrders();

  /// The active orders saved on the device, or `null` when there are none.
  Future<Saved<List<Order>>?> savedOrders();

  Future<Order> byId(String id);

  Future<Saved<Order>?> savedOrder(String id);

  /// Adds a note, files, or both, and returns the updated order. The API scans
  /// every file before it stores anything (FR-041).
  Future<Order> addEvidence(
    String orderId, {
    String note = '',
    List<DeviceFile> files = const [],
  });

  /// Sends a file, a text, or both through the creative validation of ADY-055.
  Future<CreativeUpload> uploadCreative(
    String orderId, {
    DeviceFile? file,
    String text = '',
  });
}

class ApiOrdersRepository implements OrdersRepository {
  ApiOrdersRepository({required this.api, this.offline});

  static const String _ordersKey = 'orders';
  static const String _orderPrefix = 'order-';

  final ApiClient api;
  final OfflineCache? offline;

  /// Long enough for a creative of 50 MB on a slow connection and its scan.
  static const uploadTimeout = Duration(minutes: 5);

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
    try {
      final json = await api.getJson('/orders/$id');
      final order = Order.fromJson(json);
      await _save(session, order, json);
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

  @override
  Future<Order> addEvidence(
    String orderId, {
    String note = '',
    List<DeviceFile> files = const [],
  }) async {
    final session = _session;
    final json = await api.postMultipart(
      '/orders/$orderId/evidence',
      fields: {if (note.isNotEmpty) 'note': note},
      files: [for (final file in files) await file.toPart('files')],
      uploadTimeout: uploadTimeout,
    );
    final order = Order.fromJson(json);
    await _save(session, order, json);
    return order;
  }

  @override
  Future<CreativeUpload> uploadCreative(
    String orderId, {
    DeviceFile? file,
    String text = '',
  }) async => CreativeUpload.fromJson(
    await api.postMultipart(
      '/orders/$orderId/creatives',
      fields: {if (text.isNotEmpty) 'text': text},
      files: [if (file != null) await file.toPart('file')],
      uploadTimeout: uploadTimeout,
    ),
  );

  Future<void> _save(
    int session,
    Order order,
    Map<String, dynamic> json,
  ) async {
    if (order.status.isEnded) {
      await _forget(session, order.id);
    } else {
      await offline?.write(session, '$_orderPrefix${order.id}', json);
    }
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
