"""
Example test cases for the groundedness checker.
Three cases: supported, unsupported, and partial (in-between).
"""

# Reference document - a sample support policy
REFERENCE_DOC = """
ACME Corp Support Policy - Version 2.1

Refund Policy:
- Full refunds are available within 30 days of purchase for defective products.
- Refunds for change of mind are available within 14 days if the product is unopened and in original packaging.
- Refunds are processed within 5-7 business days after we receive the returned item.
- Shipping costs are non-refundable unless the product was defective.
- Digital products (software licenses, subscriptions) are not eligible for refunds after activation.

Warranty:
- All hardware products come with a 1-year limited warranty from date of purchase.
- Warranty covers manufacturing defects only, not accidental damage or misuse.
- Extended warranty can be purchased within 30 days of original purchase for an additional 2 years.
- Warranty claims require proof of purchase and product serial number.

Shipping:
- Standard shipping takes 3-5 business days within the continental US.
- Express shipping (1-2 business days) is available for an additional fee.
- International shipping takes 7-14 business days depending on destination.
- Free standard shipping on orders over $50.

Customer Support:
- Support hours: Monday-Friday 9am-6pm EST, Saturday 10am-4pm EST.
- Contact via email (support@acmecorp.com), phone (1-800-ACME-CORP), or live chat.
- Response time: within 24 hours for email, within 2 hours for phone/chat during business hours.
- Technical support for software products requires a valid subscription.
"""


# Test Case 1: SUPPORTED - Answer is fully grounded in the reference
SUPPORTED_ANSWER = """
You can get a full refund within 30 days if your product is defective. 
Refunds are processed within 5-7 business days after we receive the return. 
Shipping costs are not refunded unless the item was defective.
"""

# Test Case 2: UNSUPPORTED - Answer makes claims not in the reference
UNSUPPORTED_ANSWER = """
You can get a full refund within 60 days for any reason, no questions asked.
We offer lifetime warranty on all products including accidental damage.
Free overnight shipping is available for all orders over $25.
Our support team is available 24/7 including holidays.
"""

# Test Case 3: PARTIAL - Answer has some supported and some unsupported claims
PARTIAL_ANSWER = """
You can return items within 14 days for a refund if they're unopened.
Refunds take about a week to process after we get the return.
We also offer a 3-year extended warranty if you buy it within 60 days.
All products come with free express shipping.
"""