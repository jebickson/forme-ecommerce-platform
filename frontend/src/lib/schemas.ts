import { z } from "zod";

export const loginSchema = z.object({
  email: z.email({ error: "Enter a valid email address." }),
  password: z.string().min(1, "Enter your password."),
  otp: z.string().trim().max(64).optional(),
});

export const userRegisterSchema = z.object({
  email: z.email({ error: "Enter a valid email address." }).trim(),
  first_name: z.string().trim().min(1, "Enter your first name.").max(100),
  last_name: z.string().trim().min(1, "Enter your last name.").max(100),
  password: z
    .string()
    .min(8, "Use at least 8 characters.")
    .max(64, "Use no more than 64 characters.")
    .regex(/[A-Z]/, "Include at least one uppercase letter.")
    .regex(/[0-9]/, "Include at least one number."),
});

export const registerSchema = userRegisterSchema
  .extend({ confirm_password: z.string().min(1, "Confirm your password.") })
  .refine((value) => value.password === value.confirm_password, {
    path: ["confirm_password"],
    error: "Passwords do not match.",
  });

export const profileSchema = z.object({
  first_name: z.string().trim().min(1).max(100),
  last_name: z.string().trim().min(1).max(100),
});

export const shippingAddressSchema = z.object({
  recipient_name: z.string().trim().min(1, "Enter the recipient’s name.").max(160),
  phone: z
    .string()
    .trim()
    .min(7, "Enter a valid phone number.")
    .max(32)
    .regex(/^[+\d][\d\s()-]+$/, "Enter a valid phone number."),
  address_line1: z.string().trim().min(1, "Enter your street address.").max(250),
  address_line2: z.string().trim().max(250),
  city: z.string().trim().min(1, "Enter your city.").max(120),
  state: z.string().trim().min(1, "Enter your state.").max(120),
  postal_code: z.string().trim().min(3, "Enter a valid postal code.").max(16),
  country: z.string().trim().min(1, "Enter your country.").max(100),
  is_default: z.boolean(),
});

export const productFormSchema = z.object({
  name: z.string().trim().min(1).max(200),
  description: z.string().max(2000),
  tags: z.string().max(1800),
  attributes: z.string().max(4000).refine((value) => {
    try {
      const parsed: unknown = JSON.parse(value || "{}");
      return typeof parsed === "object" && parsed !== null && !Array.isArray(parsed) && Object.values(parsed).every((item) => typeof item === "string");
    } catch { return false; }
  }, "Enter product attributes as a JSON object with text values."),
  sku: z.string().trim().min(1).max(64),
  price: z.number().finite().min(0).max(99_999_999.99),
  compare_at_price: z.number().finite().min(0).max(99_999_999.99).nullable(),
  is_active: z.boolean(),
  is_published: z.boolean(),
  stock_quantity: z.number().int().min(0),
  category_id: z.string(),
  image_url: z
    .string()
    .trim()
    .refine(
      (value) => !value || /^https?:\/\/\S+$/i.test(value),
      "Use an HTTP or HTTPS image URL.",
    ),
});

const safeImageUrl = z
  .string()
  .url()
  .refine((value) => /^https?:\/\//i.test(value), "Use an HTTP or HTTPS URL.");

export const productCreateSchema = z.object({
  name: z.string().trim().min(1).max(200),
  description: z.string().max(2000).nullable(),
  sku: z.string().trim().min(1).max(64),
  price: z.number().finite().min(0).max(99_999_999.99),
  compare_at_price: z.number().finite().min(0).max(99_999_999.99).nullable().optional(),
  is_active: z.boolean().default(true),
  is_published: z.boolean().default(true),
  stock_quantity: z.number().int().min(0),
  category_id: z.uuid().nullable(),
  image_urls: z.array(safeImageUrl).max(20),
  tags: z.array(z.string().trim().min(1).max(60)).max(30).default([]),
  attributes: z.record(z.string(), z.string().max(200)).default({}),
});

export const productUpdateSchema = productCreateSchema.partial().extend({
  expected_stock_quantity: z.number().int().min(0).optional(),
});

export type LoginValues = z.infer<typeof loginSchema>;
export type RegisterValues = z.infer<typeof registerSchema>;
export type ProfileValues = z.infer<typeof profileSchema>;
export type ShippingAddressValues = z.infer<typeof shippingAddressSchema>;
export type ProductFormValues = z.infer<typeof productFormSchema>;
