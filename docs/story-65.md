# Story #65 — Order and chat notifications

## Source and scope

Epic: Notifications. Backlog priority Should, estimate 5 (ADY-065).
Primary requirements: COM-003, FR-128. Builds on [story #44](story-44.md).

> As an order participant, I want an in-app and email notification when the other party acts
> on our order or starts a chat with me, so I can respond without checking every order.

FR-128 lists these events for Android push; this story sends their in-app and email copies
through the notifications of story #44 (COM-003 leaves other notifications TBD). Each one
links to the order or chat it is about.

## Events

| Event                                          | Recipient                                  | Kind                                              |
| ---------------------------------------------- | ------------------------------------------ | ------------------------------------------------- |
| A chat starts about a listing                  | The listing owner                          | `chat_started`                                    |
| The listing owner creates an order in a chat   | The other participant                      | `order_created`                                   |
| The customer pays (Mono hold)                  | The provider, with the start-work deadline | `order_paid`                                      |
| The provider starts work                       | The customer                               | `work_started`                                    |
| The provider submits the work                  | The customer                               | `work_submitted`                                  |
| The customer asks for changes                  | The provider, with the message             | `changes_requested`                               |
| The provider agrees to or declines the changes | The customer                               | `changes_agreed` / `changes_declined`             |
| The customer accepts the work                  | The provider                               | `work_accepted`                                   |
| The customer cancels before work starts        | The provider                               | `order_canceled`                                  |
| The provider rejects before work starts        | The customer                               | `order_rejected`                                  |
| The start timeout cancels a paid order         | Both participants                          | `order_timed_out`                                 |
| A participant proposes a new price (ADY-060)   | The other participant, old → new price     | `price_change_proposed`                           |
| The other participant accepts or declines it   | The proposer                               | `price_change_accepted` / `price_change_declined` |

The person who acted is not notified. Starting a chat that already exists notifies nobody.
Withdrawing a price proposal notifies nobody. Since [story #60](story-60.md) every event
above is also pushed to the recipient's Android devices, and a new chat message is pushed
(push only, no in-app notification or email).

## How it works

`notifications/events.py` builds each message; the chat, order, payment, workflow, and
review services call it right after their change is committed. A notification that cannot
be emailed is recorded as `failed` (story #44, retried by ADY-066) and never undoes or blocks
the action itself.

## Automated acceptance

`backend/tests/test_order_notifications.py`: the chat owner is notified once; a new order
reaches the customer with the price; payment reaches the provider with the deadline; the
full review cycle (start, submit, request changes, agree, submit, decline, accept) notifies
the other side each time and never the actor; cancel and reject say whether Mono released
funds; the start timeout notifies both; a mail outage still lets the action succeed.

## Manual demo

1. `just up-detached --wait`, `just seed`. Sign in as a customer and start a chat on a
   provider's offering: the provider's **Notifications** page and Mailpit show
   "New chat about your listing".
2. As the provider create an order; as the customer pay it on the Mono mock page; as the
   provider start work and submit it; as the customer accept. After each step the other
   participant has a new notification and email.
