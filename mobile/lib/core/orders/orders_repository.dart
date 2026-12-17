import '../api/api_client.dart';
import '../device/device_file.dart';
import 'order.dart';

/// The signed-in user's orders as customer or provider.
abstract interface class OrdersRepository {
  Future<List<Order>> myOrders();

  Future<Order> byId(String id);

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
  ApiOrdersRepository({required this.api});

  final ApiClient api;

  /// Long enough for a creative of 50 MB on a slow connection and its scan.
  static const uploadTimeout = Duration(minutes: 5);

  @override
  Future<List<Order>> myOrders() async {
    final items = await api.getJsonList('/orders');
    return items
        .whereType<Map<String, dynamic>>()
        .map(Order.fromJson)
        .toList(growable: false);
  }

  @override
  Future<Order> byId(String id) async =>
      Order.fromJson(await api.getJson('/orders/$id'));

  @override
  Future<Order> addEvidence(
    String orderId, {
    String note = '',
    List<DeviceFile> files = const [],
  }) async => Order.fromJson(
    await api.postMultipart(
      '/orders/$orderId/evidence',
      fields: {if (note.isNotEmpty) 'note': note},
      files: [for (final file in files) await file.toPart('files')],
      uploadTimeout: uploadTimeout,
    ),
  );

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
}
