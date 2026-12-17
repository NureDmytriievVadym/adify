/// Formatting shared by the listing screens, matching the web client's wording.
String formatUah(double amount) {
  final whole = amount == amount.roundToDouble();
  final text = whole ? amount.toStringAsFixed(0) : amount.toStringAsFixed(2);
  final parts = text.split('.');
  final grouped = _groupThousands(parts.first);
  return parts.length > 1 ? '$grouped.${parts[1]} UAH' : '$grouped UAH';
}

String _groupThousands(String digits) {
  final buffer = StringBuffer();
  for (var i = 0; i < digits.length; i++) {
    if (i > 0 && (digits.length - i) % 3 == 0) buffer.write(',');
    buffer.write(digits[i]);
  }
  return buffer.toString();
}

const _months = [
  'January',
  'February',
  'March',
  'April',
  'May',
  'June',
  'July',
  'August',
  'September',
  'October',
  'November',
  'December',
];

/// "12 December 2026", the web client's long date.
String formatDay(DateTime date) =>
    '${date.day} ${_months[date.month - 1]} ${date.year}';

/// "09:05" in local time, for chat bubbles.
String formatTime(DateTime time) {
  final local = time.toLocal();
  final hours = local.hour.toString().padLeft(2, '0');
  final minutes = local.minute.toString().padLeft(2, '0');
  return '$hours:$minutes';
}

/// "14:05" today, "16 December 2026, 14:05" on any other day.
String formatUpdated(DateTime time, {DateTime? now}) {
  final local = time.toLocal();
  final today = now ?? DateTime.now();
  final sameDay =
      local.year == today.year &&
      local.month == today.month &&
      local.day == today.day;
  return sameDay
      ? formatTime(local)
      : '${formatDay(local)}, ${formatTime(local)}';
}

String formatDelivery(int? days) =>
    days == null ? 'To be agreed' : '$days ${days == 1 ? 'day' : 'days'}';

String formatSize(int bytes) {
  if (bytes < 1024) return '$bytes B';
  if (bytes < 1024 * 1024) return '${(bytes / 1024).round()} KB';
  return '${(bytes / (1024 * 1024)).toStringAsFixed(1)} MB';
}

/// "Banner", from "digital-banner", for a slug the category list does not know.
String prettifySlug(String slug) => slug
    .split('-')
    .where((part) => part.isNotEmpty)
    .map((part) => part[0].toUpperCase() + part.substring(1))
    .join(' ');
