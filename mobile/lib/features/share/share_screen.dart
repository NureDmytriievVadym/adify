import 'package:material_ui/material_ui.dart';

import '../../core/api/api_exception.dart';
import '../../core/device/device_file.dart';
import '../../core/device/device_files.dart';
import '../../core/device/incoming_share.dart';
import '../../core/format.dart';
import '../../core/orders/order.dart';
import '../../core/orders/orders_repository.dart';
import '../../core/widgets/message_view.dart';
import '../../core/widgets/problem_text.dart';
import '../orders/order_status_badge.dart';

enum _Purpose { evidence, creative }

/// Attaches content shared from another app to an order the user chooses, as
/// evidence or as a creative (ADY-061). What is acceptable is the API's answer;
/// this screen only offers the orders the API would take it for.
class ShareScreen extends StatefulWidget {
  const ShareScreen({
    super.key,
    required this.incoming,
    required this.repository,
    required this.onAttached,
    required this.onClose,
  });

  final IncomingShare incoming;
  final OrdersRepository repository;

  /// Called with the order and a confirmation to show.
  final void Function(String orderId, String message) onAttached;
  final VoidCallback onClose;

  @override
  State<ShareScreen> createState() => _ShareScreenState();
}

class _ShareScreenState extends State<ShareScreen> {
  final _text = TextEditingController();

  SharedContent? _content;
  List<DeviceFile> _files = const [];
  _Purpose _purpose = _Purpose.evidence;

  List<Order>? _orders;
  String? _ordersError;
  String? _orderId;

  bool _sending = false;
  String? _error;
  List<CreativeCheck>? _report;

  @override
  void initState() {
    super.initState();
    widget.incoming.addListener(_onIncoming);
    _show(widget.incoming.content);
    _loadOrders();
  }

  @override
  void dispose() {
    widget.incoming.removeListener(_onIncoming);
    _text.dispose();
    super.dispose();
  }

  /// A second share replaces the first one, even while it is being sent.
  void _onIncoming() {
    final next = widget.incoming.content;
    if (next == null || identical(next, _content)) return;
    setState(() => _show(next));
    _loadOrders();
  }

  void _show(SharedContent? content) {
    _content = content;
    _files = content?.files ?? const [];
    _text.text = content?.text ?? '';
    _orderId = null;
    _sending = false;
    _clearAnswer();
  }

  void _clearAnswer() {
    _error = null;
    _report = null;
  }

  Future<void> _loadOrders() async {
    setState(() {
      _orders = null;
      _ordersError = null;
    });
    try {
      final orders = await widget.repository.myOrders();
      if (mounted) setState(() => _orders = orders);
    } on ApiException catch (error) {
      if (mounted) setState(() => _ordersError = error.message);
    }
  }

  bool _accepts(Order order) => switch (_purpose) {
    _Purpose.evidence => order.status.acceptsEvidence,
    _Purpose.creative => order.creativeUploadAllowed,
  };

  Future<void> _attach() async {
    final orderId = _orderId;
    if (_sending || orderId == null) return;
    final content = _content;
    setState(() {
      _sending = true;
      _clearAnswer();
    });
    // The user may have left or shared something else in the meantime.
    bool isCurrent() => mounted && identical(content, _content);

    try {
      final text = _text.text.trim();
      switch (_purpose) {
        case _Purpose.evidence:
          await widget.repository.addEvidence(
            orderId,
            note: text,
            files: _files,
          );
          if (isCurrent()) widget.onAttached(orderId, 'Evidence attached.');
        case _Purpose.creative:
          final upload = await widget.repository.uploadCreative(
            orderId,
            file: _files.firstOrNull,
            text: text,
          );
          if (!isCurrent()) return;
          if (upload.accepted) {
            widget.onAttached(orderId, 'Creative checked and attached.');
          } else {
            setState(() {
              _sending = false;
              _report = upload.report;
            });
          }
      }
    } on ApiException catch (error) {
      if (!isCurrent()) return;
      setState(() {
        _sending = false;
        _error = error.message;
      });
    }
  }

  @override
  Widget build(BuildContext context) {
    final content = _content;
    final nothingUsable =
        content == null || (content.files.isEmpty && content.text == null);

    return PopScope(
      canPop: false,
      onPopInvokedWithResult: (didPop, _) {
        if (!didPop && !_sending) widget.onClose();
      },
      child: Scaffold(
        appBar: AppBar(
          leading: IconButton(
            tooltip: 'Cancel',
            onPressed: _sending ? null : widget.onClose,
            icon: const Icon(Icons.close),
          ),
          title: const Text('Attach to an order'),
        ),
        body: nothingUsable
            ? MessageView(
                icon: Icons.insert_drive_file_outlined,
                title: 'Nothing to attach',
                message: 'The other app did not give Adify a file it can read. Save the file on your device and share it again.',
                action: FilledButton(
                  onPressed: widget.onClose,
                  child: const Text('Close'),
                ),
              )
            : _buildForm(content),
        bottomNavigationBar: nothingUsable ? null : _buildAction(),
      ),
    );
  }

  Widget _buildForm(SharedContent content) {
    final theme = Theme.of(context);
    final evidence = _purpose == _Purpose.evidence;

    return ListView(
      padding: const EdgeInsets.fromLTRB(20, 12, 20, 24),
      children: [
        for (final file in _files)
          ListTile(
            contentPadding: EdgeInsets.zero,
            leading: const Icon(Icons.insert_drive_file_outlined),
            title: Text(
              file.name,
              maxLines: 1,
              overflow: TextOverflow.ellipsis,
            ),
            subtitle: Text(formatSize(file.size)),
            trailing: _files.length == 1
                ? null
                : IconButton(
                    tooltip: 'Remove ${file.name}',
                    onPressed: _sending
                        ? null
                        : () => setState(() {
                            _files = [
                              for (final other in _files)
                                if (!identical(other, file)) other,
                            ];
                            _clearAnswer();
                          }),
                    icon: const Icon(Icons.close),
                  ),
          ),
        if (content.skipped > 0)
          ProblemText(
            content.skipped == 1
                ? '1 shared file could not be added.'
                : '${content.skipped} shared files could not be added.',
          ),
        const SizedBox(height: 12),
        SegmentedButton<_Purpose>(
          segments: const [
            ButtonSegment(value: _Purpose.evidence, label: Text('Evidence')),
            ButtonSegment(value: _Purpose.creative, label: Text('Creative')),
          ],
          selected: {_purpose},
          onSelectionChanged: _sending
              ? null
              : (selected) => setState(() {
                  _purpose = selected.single;
                  _orderId = null;
                  _clearAnswer();
                }),
        ),
        const SizedBox(height: 16),
        TextField(
          controller: _text,
          enabled: !_sending,
          minLines: 1,
          maxLines: 4,
          decoration: InputDecoration(
            labelText: evidence
                ? 'What does this evidence show? (optional)'
                : 'Caption or text (optional)',
          ),
        ),
        const SizedBox(height: 20),
        Text(
          'Choose the order',
          style: theme.textTheme.titleSmall?.copyWith(
            fontWeight: FontWeight.w600,
          ),
        ),
        const SizedBox(height: 8),
        ..._buildOrders(),
      ],
    );
  }

  List<Widget> _buildOrders() {
    final orders = _orders;
    final error = _ordersError;
    if (error != null) {
      return [
        ProblemText(error),
        Align(
          alignment: AlignmentDirectional.centerStart,
          child: TextButton(
            onPressed: _loadOrders,
            child: const Text('Try again'),
          ),
        ),
      ];
    }
    if (orders == null) {
      return const [Center(child: CircularProgressIndicator())];
    }
    final eligible = orders.where(_accepts).toList(growable: false);
    if (eligible.isEmpty) {
      return [
        Text(switch (_purpose) {
          _Purpose.evidence =>
            'You have no orders that accept evidence. It can be added '
                'while an order is in progress or in review.',
          _Purpose.creative =>
            'You have no orders that accept a creative. The customer can '
                'add one before the provider starts work.',
        }, key: const ValueKey('no-eligible-orders')),
      ];
    }
    return [
      for (final order in eligible)
        Card(
          clipBehavior: Clip.antiAlias,
          child: ListTile(
            key: ValueKey('share-order-${order.id}'),
            selected: order.id == _orderId,
            enabled: !_sending,
            leading: Icon(
              order.id == _orderId
                  ? Icons.radio_button_checked
                  : Icons.radio_button_unchecked,
            ),
            title: Text(
              order.listing.title,
              maxLines: 1,
              overflow: TextOverflow.ellipsis,
            ),
            subtitle: Text(
              order.details,
              maxLines: 1,
              overflow: TextOverflow.ellipsis,
            ),
            trailing: OrderStatusBadge(status: order.status),
            onTap: () => setState(() {
              _orderId = order.id;
              _clearAnswer();
            }),
          ),
        ),
    ];
  }

  Widget _buildAction() {
    final evidence = _purpose == _Purpose.evidence;
    final tooManyFiles = !evidence && _files.length > 1;
    final report = _report;
    final error = _error;

    return SafeArea(
      child: Padding(
        padding: const EdgeInsets.fromLTRB(20, 8, 20, 12),
        child: Column(
          mainAxisSize: MainAxisSize.min,
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            if (tooManyFiles)
              const ProblemText(
                'A creative is one file. Remove the others first.',
              ),
            if (error != null) ProblemText(error),
            if (report != null) _Report(report),
            const SizedBox(height: 8),
            FilledButton(
              key: const ValueKey('share-attach'),
              onPressed: _sending || _orderId == null || tooManyFiles
                  ? null
                  : _attach,
              child: Text(switch ((_sending, evidence)) {
                (true, true) => 'Uploading and scanning…',
                (true, false) => 'Checking…',
                (false, true) => 'Attach evidence',
                (false, false) => 'Check and attach',
              }),
            ),
          ],
        ),
      ),
    );
  }
}

/// The validation report of a rejected creative, as on the web (FR-123).
class _Report extends StatelessWidget {
  const _Report(this.checks);

  final List<CreativeCheck> checks;

  @override
  Widget build(BuildContext context) {
    final scheme = Theme.of(context).colorScheme;
    return ConstrainedBox(
      constraints: BoxConstraints(
        maxHeight: MediaQuery.sizeOf(context).height * 0.35,
      ),
      child: ListView(
        shrinkWrap: true,
        children: [
          const ProblemText(
            'The creative did not pass the checks and was not attached.',
          ),
          for (final check in checks)
            ListTile(
              dense: true,
              contentPadding: EdgeInsets.zero,
              leading: Icon(
                check.passed ? Icons.check_circle : Icons.cancel,
                semanticLabel: check.passed ? 'Passed' : 'Failed',
                color: check.passed ? scheme.primary : scheme.error,
              ),
              title: Text(check.label),
              subtitle: Text(
                check.passed
                    ? check.actual
                    : '${check.actual}; allowed: ${check.allowed}',
              ),
            ),
        ],
      ),
    );
  }
}
