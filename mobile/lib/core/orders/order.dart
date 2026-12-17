import '../listings/listing.dart' show ListingType;

/// A marketplace order from the signed-in participant's side (`GET /api/v1/orders`).
class Order {
  const Order({
    required this.id,
    required this.status,
    required this.details,
    required this.priceUah,
    required this.amountDueUah,
    required this.deadline,
    required this.stages,
    required this.listing,
    required this.chatId,
    required this.isListingOwner,
    required this.customer,
    required this.provider,
    required this.createdAt,
    required this.paidAt,
    required this.workStartedAt,
    required this.completedAt,
    required this.canceledAt,
  });

  factory Order.fromJson(Map<String, dynamic> json) {
    final listing = json['listing'];
    final customer = json['customer'];
    final provider = json['provider'];
    return Order(
      id: _string(json, 'id'),
      status: OrderStatus.fromJson(json['status']),
      details: json['details'] is String ? json['details'] as String : '',
      priceUah: _number(json['price_uah'], 'price_uah'),
      amountDueUah: _optionalNumber(json['amount_due_uah']),
      deadline: _optionalDate(json['deadline']),
      stages: _list(json['stages'])
          .whereType<Map<String, dynamic>>()
          .map(OrderStage.fromJson)
          .toList(growable: false),
      listing: OrderListing.fromJson(
        listing is Map<String, dynamic>
            ? listing
            : throw const FormatException('Missing order listing.'),
      ),
      chatId: json['chat_id'] as String?,
      isListingOwner: json['is_listing_owner'] == true,
      customer: OrderParty.fromJson(
        customer is Map<String, dynamic>
            ? customer
            : throw const FormatException('Missing order customer.'),
      ),
      provider: OrderParty.fromJson(
        provider is Map<String, dynamic>
            ? provider
            : throw const FormatException('Missing order provider.'),
      ),
      createdAt: _date(json, 'created_at'),
      paidAt: _optionalDate(json['paid_at']),
      workStartedAt: _optionalDate(json['work_started_at']),
      completedAt: _optionalDate(json['completed_at']),
      canceledAt: _optionalDate(json['canceled_at']),
    );
  }

  final String id;
  final OrderStatus status;
  final String details;
  final double priceUah;

  /// What the customer pays now while payment is awaited, if anything.
  final double? amountDueUah;
  final DateTime? deadline;
  final List<OrderStage> stages;
  final OrderListing listing;
  final String? chatId;
  final bool isListingOwner;
  final OrderParty customer;
  final OrderParty provider;
  final DateTime createdAt;
  final DateTime? paidAt;
  final DateTime? workStartedAt;
  final DateTime? completedAt;
  final DateTime? canceledAt;

  int get completedStages => stages.where((stage) => stage.isCompleted).length;
}

enum OrderStatus {
  awaitingPayment,
  paid,
  inProgress,
  inReview,
  disputed,
  done,
  canceled,
  rejected;

  static OrderStatus fromJson(Object? value) => switch (value) {
    'awaiting_payment' => awaitingPayment,
    'paid' => paid,
    'in_progress' => inProgress,
    'in_review' => inReview,
    'disputed' => disputed,
    'done' => done,
    'canceled' => canceled,
    'rejected' => rejected,
    _ => throw FormatException('Unknown order status: $value'),
  };

  String get label => switch (this) {
    awaitingPayment => 'Awaiting payment',
    paid => 'Paid',
    inProgress => 'In progress',
    inReview => 'In review',
    disputed => 'Disputed',
    done => 'Done',
    canceled => 'Canceled',
    rejected => 'Rejected',
  };

  bool get isEnded => this == done || this == canceled || this == rejected;
}

class OrderParty {
  const OrderParty({
    required this.id,
    required this.displayName,
    required this.role,
  });

  factory OrderParty.fromJson(Map<String, dynamic> json) => OrderParty(
    id: _string(json, 'id'),
    displayName: _string(json, 'display_name'),
    role: _string(json, 'role'),
  );

  final String id;
  final String displayName;
  final String role;

  String get initials {
    final parts = displayName.trim().split(RegExp(r'\s+'));
    final first = parts.first;
    final last = parts.length > 1 ? parts.last : parts.first;
    return '${first[0]}${last[0]}'.toUpperCase();
  }
}

class OrderListing {
  const OrderListing({
    required this.id,
    required this.title,
    required this.type,
  });

  factory OrderListing.fromJson(Map<String, dynamic> json) => OrderListing(
    id: _string(json, 'id'),
    title: _string(json, 'title'),
    type: ListingType.fromJson(json['type']),
  );

  final String id;
  final String title;
  final ListingType type;
}

class OrderStage {
  const OrderStage({
    required this.id,
    required this.title,
    required this.deadline,
    required this.completedAt,
    required this.completedBy,
  });

  factory OrderStage.fromJson(Map<String, dynamic> json) {
    final completedBy = json['completed_by'];
    return OrderStage(
      id: _string(json, 'id'),
      title: _string(json, 'title'),
      deadline: _optionalDate(json['deadline']),
      completedAt: _optionalDate(json['completed_at']),
      completedBy: completedBy is Map<String, dynamic>
          ? OrderParty.fromJson(completedBy)
          : null,
    );
  }

  final String id;
  final String title;
  final DateTime? deadline;
  final DateTime? completedAt;
  final OrderParty? completedBy;

  bool get isCompleted => completedAt != null;
}

String _string(Map<String, dynamic> json, String key) {
  final value = json[key];
  if (value is String) return value;
  throw FormatException('Missing or invalid "$key" in the order payload.');
}

double _number(Object? value, String key) => switch (value) {
  num() => value.toDouble(),
  String() =>
    double.tryParse(value) ??
        (throw FormatException('Invalid "$key" in the order payload.')),
  _ => throw FormatException('Missing "$key" in the order payload.'),
};

double? _optionalNumber(Object? value) => switch (value) {
  num() => value.toDouble(),
  String() => double.tryParse(value),
  _ => null,
};

DateTime? _optionalDate(Object? value) {
  if (value is! String || value.isEmpty) return null;
  return DateTime.tryParse(value);
}

DateTime _date(Map<String, dynamic> json, String key) {
  final raw = _string(json, key);
  final parsed = DateTime.tryParse(raw);
  if (parsed == null) throw FormatException('Invalid date in "$key".');
  return parsed;
}

List<dynamic> _list(Object? value) => value is List ? value : const [];
