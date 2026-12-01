/**
 * Checkout: price the cart, compute tax, authorize payment, create the order.
 * Publishes `order.created` / `order.paid` events. Notifications are NOT sent
 * here (no notification service exists yet).
 */
import type { Principal } from "../auth/jwt.js";

export interface CartItem {
  sku: string;
  unitPriceCents: number;
  quantity: number;
}

export interface PaymentGateway {
  authorize(tenantId: string, amountCents: number, paymentToken: string): Promise<{ authId: string }>;
}

export interface EventPublisher {
  publish(topic: string, payload: Record<string, unknown>): Promise<void>;
}

export interface Order {
  orderId: string;
  tenantId: string;
  customerId: string;
  subtotalCents: number;
  taxCents: number;
  totalCents: number;
  status: "created" | "paid";
  paymentAuthId?: string;
}

export class CheckoutError extends Error {}

export function priceCart(items: CartItem[]): number {
  if (items.length === 0) throw new CheckoutError("cart is empty");
  return items.reduce((sum, i) => {
    if (i.quantity <= 0) throw new CheckoutError(`invalid quantity for ${i.sku}`);
    return sum + i.unitPriceCents * i.quantity;
  }, 0);
}

export function computeTax(subtotalCents: number, taxRate: number): number {
  return Math.round(subtotalCents * taxRate);
}

export async function checkout(
  principal: Principal,
  items: CartItem[],
  taxRate: number,
  paymentToken: string,
  gateway: PaymentGateway,
  events: EventPublisher,
  newId: () => string = () => crypto.randomUUID(),
): Promise<Order> {
  const subtotalCents = priceCart(items);
  const taxCents = computeTax(subtotalCents, taxRate);
  const order: Order = {
    orderId: newId(),
    tenantId: principal.tenantId,
    customerId: principal.subject,
    subtotalCents,
    taxCents,
    totalCents: subtotalCents + taxCents,
    status: "created",
  };
  await events.publish("order.created", { ...order });

  const { authId } = await gateway.authorize(order.tenantId, order.totalCents, paymentToken);
  order.status = "paid";
  order.paymentAuthId = authId;
  await events.publish("order.paid", { orderId: order.orderId, tenantId: order.tenantId });
  return order;
}
