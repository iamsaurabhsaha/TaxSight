// Public, federal topics only. No return data or user-supplied text goes to the IRS.
export const businessGuide = {
  title: "LLCs and expenses",
  match: /\b(llcs?|business expenses?|business losses|schedule c|sole proprietor\w*|self.employ\w*)\b/i,
  answer: "Forming an LLC alone doesn’t lower your tax rate. For a single owner using the default federal treatment, business results generally flow to the owner’s return. Ordinary and necessary costs of running a real business can reduce its taxable profit. Personal expenses don’t qualify. Startup costs and equipment may have different timing rules, and limits can apply to losses against other income. Are you already operating, or still getting started?",
  path: "/publications/p334",
};
const topics = [
  {
    title: "Credits vs. deductions",
    match: /\b(credits?|deductions?|write[- ]?offs?|save (on )?tax(es)?)\b/i,
    answer: "A deduction lowers the income you’re taxed on. A credit reduces the tax itself. For example, at a 12% marginal rate, a $100 deduction might save $12, while a $100 credit could reduce tax by $100. Some credits are refundable, so you may benefit even when your tax is already zero.",
    path: "/credits-and-deductions-for-individuals",
  },
  {
    title: "How tax brackets work",
    match: /\b(brackets?|marginal|tax rates?|pay raise|higher rate)\b/i,
    answer: "Federal income tax works in layers. If a raise puts part of your taxable income in a higher bracket, only the portion in that bracket gets the higher rate. Filing status and tax year determine where the brackets start.",
    path: "/filing/federal-income-tax-rates-and-brackets",
  },
  {
    title: "What is AGI?",
    match: /\b(agi|magi|adjusted gross income)\b/i,
    answer: "Adjusted gross income (AGI) starts with taxable income sources and subtracts eligible adjustments, such as deductible student loan interest. The standard or itemized deduction comes later. Modified AGI adds back certain amounts depending on the benefit you’re checking.",
    path: "/filing/adjusted-gross-income",
  },
  {
    title: "Paycheck withholding",
    match: /\b(w-?4|withhold\w*|withheld|paycheck)\b/i,
    answer: "Withholding is tax paid from your paycheck during the year. A new job, second income or household change can affect how much to withhold. The IRS estimator uses your pay information to help you review your federal Form W-4. Keep your pay details out of this chat.",
    path: "/individuals/tax-withholding-estimator",
  },
  {
    title: "Standard or itemized?",
    match: /\b(standard deduction|itemiz\w*|schedule a|mortgage interest|property tax\w*|charit\w*)\b/i,
    answer: "If you can choose, compare the standard deduction for your filing status with your allowable Schedule A expenses. Eligible mortgage interest, property taxes and donations can count, subject to limits. The larger deduction generally lowers taxable income more. Some filers must itemize.",
    path: "/taxtopics/tc501",
  },
  {
    title: "Choosing a filing status",
    match: /\b(filing status|married|jointly|separately|head of household|single)\b/i,
    answer: "Start with your marital status on the last day of the tax year. Household support, qualifying relatives and special rules for a spouse’s death can also affect your options. The IRS filing status guide links to a questionnaire for your situation.",
    path: "/filing/filing-status",
  },
  {
    title: "Filing extensions",
    match: /\b(extensions?|extend|more time to file)\b/i,
    answer: "A federal filing extension gives you more time to submit the return. The usual payment deadline still applies. Check the IRS instructions for how to request an extension and pay the amount you expect to owe.",
    path: "/filing/get-an-extension-to-file-your-tax-return",
  },
  businessGuide,
  {
    title: "Documents to gather",
    match: /\b(documents?|paperwork|w-?2s?|1099\w*|forms? do i need)\b/i,
    answer: "Gather income records such as W-2s and applicable 1099s, plus records of estimated payments and receipts for deductions or credits you plan to claim. The IRS checklist covers additional records based on your situation.",
    path: "/filing/gather-your-documents",
  },
  {
    title: "Track a federal refund",
    match: /\b(refund status|track.{0,15}refund|where.{0,15}refund|when.{0,25}refund)\b/i,
    answer: "Use the IRS Where’s My Refund? tool for a federal return you already filed. TaxSight cannot see its status. Enter identifiers only on the official site. A state refund needs a separate check with your state.",
    path: "/refunds",
  },
  {
    title: "How to file",
    match: /\b(how (do i|can i|to) file|e-?file|free file|deadlines?|due date)\b/i,
    answer: "The IRS lists electronic filing options, volunteer help, professional preparation and paper filing. Check the correct tax year and any special deadlines on the IRS site. TaxSight can help organize a 2025 estimate, but it cannot submit a return.",
    path: "/filing/individuals/how-to-file",
  },
];

export const topicNames = topics.map(t => t.title);

export function answerTopic(text: string) {
  // Prefer an explicit topic or a specific deduction over the broad introductory answer.
  const topic = topics.find(t => t.title === text) ?? topics.slice(1).find(t => t.match.test(text)) ??
    (topics[0].match.test(text) ? topics[0] : undefined);
  return topic ?? {
    title: "More tax questions",
    answer: "I don’t have a reliable answer for that question in this guide. For a specific federal tax situation, try the IRS Interactive Tax Assistant. For state questions, check the relevant state tax agency.",
    path: "/help/ita",
  };
}
