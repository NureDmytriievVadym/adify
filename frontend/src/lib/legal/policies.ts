// ADY-047 (SRS §2.4, OTH-003, OTH-004): the platform policies, drafted from the SRS rules.
// They are DRAFTS. The product owner and external legal counsel finalize and approve them
// before launch (ADY-047-T3), so every point the SRS leaves open says so instead of guessing.

export interface PolicySection {
  heading: string;
  paragraphs?: string[];
  items?: string[];
}

export interface Policy {
  slug: string;
  title: string;
  summary: string;
  sections: PolicySection[];
}

export const POLICY_STATUS = 'Draft 1 for legal review, December 2026';

export const TERMS_SLUG = 'terms-of-service';
export const PRIVACY_SLUG = 'privacy-policy';

export const policies: Policy[] = [
  {
    slug: TERMS_SLUG,
    title: 'Terms of service',
    summary: 'The rules for using Adify as a customer or a provider.',
    sections: [
      {
        heading: 'What Adify is',
        paragraphs: [
          'Adify is a marketplace for internet advertising in Ukraine. Customers request advertising, providers offer advertising placements or services, and Adify gives both sides listings, chat, orders, payment through escrow, review, reports and moderation.',
        ],
      },
      {
        heading: 'Who can use it',
        items: [
          'Registration needs a Ukrainian phone number (+380) and an email address. Both must be verified before you can reveal phone numbers, start chats, create listings or place orders.',
          'An account has exactly one marketplace role, customer or provider.',
          'You are responsible for what happens under your account. Keep your password private.',
          'An account banned by a moderator cannot be registered again with the same email address or phone number.',
        ],
      },
      {
        heading: 'Listings and orders',
        items: [
          'A listing describes an advertising placement or service (an offer) or a request for one. Offers must include a placement specification.',
          'An order records what was agreed between one customer and one provider. Changes after work has started need both participants to agree.',
          'Keep all written contact inside Adify chat. Only a listing owner’s phone number can be revealed, through the “Reveal phone number” action.',
        ],
      },
      {
        heading: 'Payments and fees',
        paragraphs: [
          'Orders are paid in UAH by bank card through Mono, and Adify holds the money in escrow until the order is completed. Adify withholds a platform commission from the provider’s payout. The full rules are in the Payment and escrow terms.',
        ],
      },
      {
        heading: 'What you must not do',
        items: [
          'Publish content that breaks the Advertising content policy, or anything illegal, deceptive or a scam.',
          'Pose as someone else, or send files that contain malware. Every upload is scanned and refused if it fails the scan.',
          'Try to move a deal, payment or contact details outside Adify.',
        ],
      },
      {
        heading: 'Moderation and account actions',
        paragraphs: [
          'Moderators can remove content and warn, suspend (7 days) or permanently ban accounts that break these terms. How reports, decisions and appeals work is in the Moderation procedures.',
        ],
      },
      {
        heading: 'Still to be confirmed by legal counsel',
        items: [
          'Adify’s liability and its limits.',
          'Governing law, dispute venue and consumer-protection wording.',
          'The date the terms take effect and how changes are announced.',
        ],
      },
    ],
  },
  {
    slug: PRIVACY_SLUG,
    title: 'Privacy policy',
    summary: 'What personal data Adify keeps, who can see it and for how long.',
    sections: [
      {
        heading: 'Data we keep',
        items: [
          'Account data: display name, email address, phone number, role and password (stored only as a hash).',
          'Marketplace data: listings, attachments, chats and chat files, orders, stages, evidence, creatives and their validation reports, tracking links, publication URLs, reviews and reports.',
          'A provider’s payout IBAN, shown only to that account.',
          'Connected social accounts and verified website domains. Access and refresh tokens from social platforms are not stored.',
          'Moderator and administrator action records.',
        ],
      },
      {
        heading: 'Who can see it',
        items: [
          'Your email address is never shown to other users. All written contact stays in Adify chat.',
          'Only a listing owner’s phone number can be revealed to other users, through the explicit “Reveal phone number” action.',
          'A moderator can read a chat only after a report about that chat has been submitted.',
          'Only administrators can read the moderator action log.',
        ],
      },
      {
        heading: 'Payments',
        paragraphs: [
          'Payments are handled by Mono. Adify does not receive or store card numbers. Payment status changes only on signed Mono notifications or status checks.',
        ],
      },
      {
        heading: 'Files',
        paragraphs: [
          'Uploaded files are scanned for malware, and their type is detected from the file itself. A file that fails the scan, or cannot be scanned, is refused.',
        ],
      },
      {
        heading: 'How long we keep it',
        items: [
          'Personal data is kept for 3 years after an account is closed, unless Ukrainian law requires longer, and is then deleted.',
          'Chats and their attachments are deleted with the chat. A deleted account’s chats are deleted too, except what must be kept for an open dispute or chargeback.',
          'Moderator action records are kept indefinitely.',
          'Automatic backups are taken daily and kept for 7 days.',
        ],
      },
      {
        heading: 'Your requests',
        paragraphs: [
          'You can ask for a copy of your data or for your account to be deleted through a support request. These requests are handled by people, so there is no self-service export in this version.',
        ],
      },
      {
        heading: 'Still to be confirmed by legal counsel',
        items: [
          'Compliance with the Law of Ukraine “On Personal Data Protection” (No. 2297-VI).',
          'Where data is stored, and the rules for processing it outside Ukraine.',
          'Legal and accounting retention periods longer than 3 years.',
          'The support contact for privacy requests.',
        ],
      },
    ],
  },
  {
    slug: 'payment-and-escrow-terms',
    title: 'Payment and escrow terms',
    summary: 'How an order is paid, held, released and refunded.',
    sections: [
      {
        heading: 'How paying works',
        items: [
          'Orders are paid only in UAH and only by bank card, through a Mono invoice.',
          'At payment the money is held on the customer’s card and is not charged yet.',
          'The hold is charged when the provider starts work. If charging fails, the order stays paid, the provider sees an error and Adify tries again.',
          'A paid order that the provider does not start within 7 days is canceled and the hold is released.',
        ],
      },
      {
        heading: 'Where the money is meanwhile',
        paragraphs: [
          'After the hold is charged, the money stays on Adify’s merchant account, recorded against the order, until the order is done, a moderator decides a dispute otherwise, or a chargeback freezes it.',
        ],
      },
      {
        heading: 'Payout to the provider',
        items: [
          'When an order is done, Adify pays the provider the order amount less the platform commission.',
          'The commission is 10% by default. An administrator can change it, and the rate that applies to an order is fixed when the order is created.',
          'The payout is a bank transfer in UAH to the IBAN in the provider’s profile.',
        ],
      },
      {
        heading: 'When a payment fails',
        paragraphs: [
          'If a payment fails or its invoice expires, the order stays awaiting payment and the customer can try again. Adify never charges an order twice.',
        ],
      },
      {
        heading: 'Refunds, disputes and chargebacks',
        paragraphs: [
          'A moderator can refund a disputed order in full or in part, or release the money to the provider (see the Dispute policy). A chargeback freezes the money held for the order until it is settled.',
        ],
      },
      {
        heading: 'Still to be confirmed by legal counsel',
        items: [
          'Consumer-protection wording for refunds and escrow.',
          'Adify’s compliance responsibilities as a payment intermediary.',
        ],
      },
    ],
  },
];

export function findPolicy(slug: string): Policy | undefined {
  return policies.find((policy) => policy.slug === slug);
}
