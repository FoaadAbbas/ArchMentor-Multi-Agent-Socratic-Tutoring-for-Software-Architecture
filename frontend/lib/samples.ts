export interface SamplePrompt {
  title: string;
  emoji: string;
  text: string;
}

export const SAMPLE_PROMPTS: SamplePrompt[] = [
  {
    title: "E-Commerce Store in Next.js",
    emoji: "🛒",
    text:
      "E-Commerce Store in Next.js. Customers can browse a product catalog with search and category filters, " +
      "view product details and reviews, and add items to a shopping cart. Shoppers must log in to checkout " +
      "with Stripe payments and view their order history. Admins manage inventory and see sales analytics. " +
      "The store must be fast, SEO-friendly, responsive on mobile, and scale to thousands of concurrent shoppers.",
  },
  {
    title: "University Course Portal",
    emoji: "🎓",
    text:
      "University Course Portal. Students sign in with their university account, browse the course catalog, " +
      "and enroll in courses. Inside a course they can download materials, submit assignments, and view their " +
      "grades. Instructors create assignments, grade submissions, and post announcements that trigger " +
      "notifications. The portal needs role-based access, must stay modular and maintainable, and handle " +
      "exam-week traffic spikes.",
  },
];
