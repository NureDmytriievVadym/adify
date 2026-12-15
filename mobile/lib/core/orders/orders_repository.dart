import '../api/api_client.dart';
import 'order.dart';

/// The signed-in user's orders as customer or provider.
abstract interface class OrdersRepository {
  Future<List<Order>> myOrders();

  Future<Order> byId(String id);
}

class ApiOrdersRepository implements OrdersRepository {
  ApiOrdersRepository({required this.api});

  final ApiClient api;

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
}
