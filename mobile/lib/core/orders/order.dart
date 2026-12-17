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
    this.evidence = const [],
    this.creatives = const [],
    this.creativeUploadAllowed = false,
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
      evidence: _list(json['evidence'])
          .whereType<Map<String, dynamic>>()
          .map(OrderEvidence.fromJson)
          .toList(growable: false),
      creatives: _list(json['creatives'])
          .whereType<Map<String, dynamic>>()
          .map(OrderCreative.fromJson)
          .toList(growable: false),
      creativeUploadAllowed: json['creative_upload_allowed'] == true,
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

  /// Evidence from both participants, oldest first (FR-041).
  final List<OrderEvidence> evidence;

  /// Creatives that passed validation, oldest first (FR-120).
  final List<OrderCreative> creatives;

  /// Whether the API accepts a creative from this viewer now.
  final bool creativeUploadAllowed;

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

  /// The states in which the API takes evidence, as on the web (FR-041).
  bool get acceptsEvidence => this == inProgress || this == inReview;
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

/// A note, files, or both from one participant (FR-041).
class OrderEvidence {
  const OrderEvidence({
    required this.id,
    required this.author,
    required this.note,
    required this.files,
    required this.createdAt,
  });

  factory OrderEvidence.fromJson(Map<String, dynamic> json) {
    final author = json['author'];
    return OrderEvidence(
      id: _string(json, 'id'),
      author: OrderParty.fromJson(
        author is Map<String, dynamic>
            ? author
            : throw const FormatException('Missing evidence author.'),
      ),
      note: json['note'] as String?,
      files: _list(json['files'])
          .whereType<Map<String, dynamic>>()
          .map(
            (file) => EvidenceFile(
              filename: _string(file, 'filename'),
              size: file['size'] as int,
            ),
          )
          .toList(growable: false),
      createdAt: _date(json, 'created_at'),
    );
  }

  final String id;
  final OrderParty author;
  final String? note;
  final List<EvidenceFile> files;
  final DateTime createdAt;
}

class EvidenceFile {
  const EvidenceFile({required this.filename, required this.size});

  final String filename;
  final int size;
}

/// A creative version that passed every check (ADY-055).
class OrderCreative {
  const OrderCreative({
    required this.id,
    required this.version,
    required this.text,
    required this.filename,
    required this.size,
    required this.createdAt,
  });

  factory OrderCreative.fromJson(Map<String, dynamic> json) => OrderCreative(
    id: _string(json, 'id'),
    version: json['version'] as int,
    text: json['text'] as String?,
    filename: json['filename'] as String?,
    size: json['size'] as int?,
    createdAt: _date(json, 'created_at'),
  );

  final String id;
  final int version;
  final String? text;
  final String? filename;
  final int? size;
  final DateTime createdAt;
}

/// The answer to a creative upload. The creative is stored only when
/// [accepted]; [report] explains every check either way (FR-123).
class CreativeUpload {
  const CreativeUpload({required this.accepted, required this.report});

  factory CreativeUpload.fromJson(Map<String, dynamic> json) => CreativeUpload(
    accepted: json['accepted'] == true,
    report: _list(json['report'])
        .whereType<Map<String, dynamic>>()
        .map(
          (check) => CreativeCheck(
            label: _string(check, 'label'),
            passed: check['passed'] == true,
            actual: _string(check, 'actual'),
            allowed: _string(check, 'allowed'),
          ),
        )
        .toList(growable: false),
  );

  final bool accepted;
  final List<CreativeCheck> report;
}

class CreativeCheck {
  const CreativeCheck({
    required this.label,
    required this.passed,
    required this.actual,
    required this.allowed,
  });

  final String label;
  final bool passed;
  final String actual;
  final String allowed;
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
