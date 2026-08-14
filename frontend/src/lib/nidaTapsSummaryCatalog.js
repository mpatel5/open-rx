/**
 * Official NIDA TAPS Tool result copy from https://nida.nih.gov/api/taps-summary
 * (online tool: https://nida.nih.gov/taps2). Verbatim snapshot for offline View Report.
 * Do not paraphrase clinical wording.
 */
export const NIDA_TAPS_SUMMARY_SOURCE = "https://nida.nih.gov/api/taps-summary";

/** @type {Record<string, {
 *   nidaDrug: string,
 *   nidaRiskLevel: string,
 *   displayTitle: string,
 *   description: string,
 *   suggestedActionIntro: string,
 *   suggestedActions: string[],
 *   additionalResources: {label: string, url: string}[],
 * }>} */
export const NIDA_TAPS_SUMMARY_BY_KEY = {
  "alcohol:minimal": {
    "nidaDrug": "Alcohol",
    "nidaRiskLevel": "Minimal",
    "displayTitle": "Alcohol Risk Level: Minimal Risk",
    "description": "Patients who report no past 12 months alcohol use are currently at minimal risk for adverse outcomes associated with alcohol use.\n\nNote: Those who report alcohol use in previous years but have not used in the past 12 months are at risk for relapse.",
    "suggestedActionIntro": "The suggested action for this risk level is to deliver a prevention message to continue abstinence.",
    "suggestedActions": [
      "For those who have never used alcohol reinforce abstinence.",
      "For those who report alcohol use in the previous years, give positive reinforcement to maintain abstinence for overall health benefits.",
      "Personalize the prevention message as much as possible.",
      "For example: support recent abstinence, identify the impact of alcohol use on medical conditions, depression as a risk for relapse to alcohol use, etc."
    ],
    "additionalResources": []
  },
  "alcohol:low": {
    "nidaDrug": "Alcohol",
    "nidaRiskLevel": "Low",
    "displayTitle": "Alcohol Risk Level: In Early Remission, But at Risk",
    "description": "Since the patient reports alcohol use during the past 12 months, they may still be at risk for adverse outcomes despite no use in the past 3 months and may meet DSM-5 criteria for Alcohol Use Disorder.",
    "suggestedActionIntro": "The suggested action for a “no recent (i.e. no past 3 months) alcohol use” result is to give positive reinforcement to maintain abstinence. Ask additional questions to determine use frequency and patterns in the previous time periods in order to better determine risk level.",
    "suggestedActions": [
      "Since the patient reports alcohol use in the past 12 months, consider exploring the severity of alcohol use through a clinical interview using DSM-5 Alcohol Use Disorder criteria as a guide.",
      "Personalize the prevention message as much as possible.",
      "For example: support recent abstinence, identify the impact of alcohol use on medical conditions, depression as a risk for relapse to alcohol use, etc.",
      "Offer a referral for counseling or a support group to maintain abstinence."
    ],
    "additionalResources": [
      {
        "label": "Alcohol's Effects on Health – NIAAA",
        "url": "https://www.niaaa.nih.gov/alcohols-effects-health"
      },
      {
        "label": "Alcohol Facts and Statistics – NIAAA",
        "url": "https://www.niaaa.nih.gov/alcohols-effects-health/alcohol-topics/alcohol-facts-and-statistics"
      },
      {
        "label": "Alcohol Interventions for Young Adults – NIAAA",
        "url": "https://www.niaaa.nih.gov/alcohols-effects-health/alcohol-interventions-young-adults"
      },
      {
        "label": "AAFP: Alcohol Use Disorders – AAFP",
        "url": "https://www.aafp.org/pubs/afp/topics/by-topic.alcohol-use-disorders.html"
      }
    ]
  },
  "alcohol:moderate": {
    "nidaDrug": "Alcohol",
    "nidaRiskLevel": "Moderate",
    "displayTitle": "Alcohol Risk Level: Problem Use - Risk for Adverse Outcomes",
    "description": "Patients with this risk level are using alcohol in ways that can have important implications for their health and may meet DSM-5 criteria for Alcohol Use Disorder at a lower level of severity. They are at risk for adverse outcomes associated with their alcohol use, including accidents.",
    "suggestedActionIntro": "The suggested intervention for patients in the “problem use” group is to explore the severity of problem use through a clinical interview using DSM-5 Alcohol Use Disorder criteria as a guide.",
    "suggestedActions": [
      "Express concern through a brief intervention and recommend quitting.",
      "Use the FRAMES components and motivational interviewing techniques (see references for specific resources) to encourage change.",
      "Provide on-site counseling or a referral for off-site counseling and/or support group to complement medication treatment.",
      "Assess and manage any co-occurring problems, such as pain and depression, that may be impacting alcohol use.",
      "Review any prescribed medications to identify those that when combined with alcohol may increase the risk of overdose (opioids, benzodiazepines).",
      "Educate patient on risks associated with combining alcohol other drugs.",
      "If patient did not report alcohol use, they may still be at risk of initiating alcohol use in the future.",
      "Advise not to use alcohol and drive.",
      "Arrange follow-up."
    ],
    "additionalResources": [
      {
        "label": "Alcohol's Effects on Health – NIAAA",
        "url": "https://www.niaaa.nih.gov/alcohols-effects-health"
      },
      {
        "label": "Alcohol Facts and Statistics – NIAAA",
        "url": "https://www.niaaa.nih.gov/alcohols-effects-health/alcohol-topics/alcohol-facts-and-statistics"
      },
      {
        "label": "Alcohol Interventions for Young Adults – NIAAA",
        "url": "https://www.niaaa.nih.gov/alcohols-effects-health/alcohol-interventions-young-adults"
      },
      {
        "label": "AAFP: Alcohol Use Disorders – AAFP",
        "url": "https://www.aafp.org/pubs/afp/topics/by-topic.alcohol-use-disorders.html"
      },
      {
        "label": "Screening, Brief Intervention & Referral to Treatment Training Manual – Yale School of Medicine",
        "url": "https://medicine.yale.edu/sbirt/implementation/tools/manuals/sbirt%20training%20manual_2012_100719_284_21902_v3.pdf"
      },
      {
        "label": "Behavioral Health Treatment Services Locator – SAMHSA",
        "url": "https://findtreatment.samhsa.gov/"
      },
      {
        "label": "Motivational Interviewing Skills Practice – NIDA",
        "url": "https://nida.nih.gov/blending-initiative/cme-ce-simulation"
      },
      {
        "label": "OARS Essential Communication Techniques – Oregon.gov",
        "url": "https://public.health.oregon.gov/HealthyPeopleFamilies/ReproductiveSexualHealth/Documents/edmat/OARSEssentialCommunicationTechniques.pdf"
      },
      {
        "label": "Principles of Drug Addiction Treatment: A Research-Based Guide (3rd ed.) - Behavioral Therapies – NIDA",
        "url": "https://archives.nida.nih.gov/publications/principles-drug-addiction-treatment-research-based-guide-third-edition"
      }
    ]
  },
  "alcohol:high": {
    "nidaDrug": "Alcohol",
    "nidaRiskLevel": "High",
    "displayTitle": "Alcohol Risk Level: High Risk for Alcohol Use Disorder",
    "description": "Patients with this result are at high risk for adverse outcomes related to alcohol use and are highly likely to meet DSM-5 criteria for an Alcohol Use Disorder.",
    "suggestedActionIntro": "The suggested intervention for this risk level is to confirm diagnosis through a clinical interview using the DSM-5 Alcohol Use Disorder criteria as a guide.",
    "suggestedActions": [
      "Express concern and recommend cessation",
      "Use the FRAMES components and motivational interviewing techniques (see references for specific resources) to encourage engagement in treatment.",
      "Consider prescribing medications to treat moderate to severe alcohol use disorder. The U.S. Food and Drug Administration (FDA) has approved three medications for treating alcohol dependence: Naltrexone, Acamprosate, and Disulfiram.",
      "Make a specific plan, including strategies for reducing the health consequences of alcohol use.",
      "For patients who are ready to quit, assess risk for withdrawal, and link to detox as indicated.",
      "Provide on-site counseling or a referral for off-site counseling and/or support group to complement medication treatment.",
      "Assess and manage any co-occurring problems, such as pain and depression, that may be impacting alcohol use.",
      "Review any prescribed medications to identify those that when combined with alcohol may increase the risk of overdose (opioids, benzodiazepines).",
      "Educate patient on risks associated with combining alcohol with other drugs.",
      "Advise not to use alcohol and drive.",
      "Arrange follow-up."
    ],
    "additionalResources": [
      {
        "label": "Alcohol's Effects on Health – NIAAA",
        "url": "https://www.niaaa.nih.gov/alcohols-effects-health"
      },
      {
        "label": "Alcohol Facts and Statistics – NIAAA",
        "url": "https://www.niaaa.nih.gov/alcohols-effects-health/alcohol-topics/alcohol-facts-and-statistics"
      },
      {
        "label": "Alcohol Interventions for Young Adults – NIAAA",
        "url": "https://www.niaaa.nih.gov/alcohols-effects-health/alcohol-interventions-young-adults"
      },
      {
        "label": "AAFP: Alcohol Use Disorders – AAFP",
        "url": "https://www.aafp.org/pubs/afp/topics/by-topic.alcohol-use-disorders.html"
      },
      {
        "label": "Screening, Brief Intervention & Referral to Treatment Training Manual – Yale School of Medicine",
        "url": "https://medicine.yale.edu/sbirt/implementation/tools/manuals/sbirt%20training%20manual_2012_100719_284_21902_v3.pdf"
      },
      {
        "label": "Behavioral Health Treatment Services Locator – SAMHSA",
        "url": "https://findtreatment.samhsa.gov/"
      },
      {
        "label": "Motivational Interviewing Skills Practice – NIDA",
        "url": "https://nida.nih.gov/blending-initiative/cme-ce-simulation"
      },
      {
        "label": "OARS Essential Communication Techniques – Oregon.gov",
        "url": "https://public.health.oregon.gov/HealthyPeopleFamilies/ReproductiveSexualHealth/Documents/edmat/OARSEssentialCommunicationTechniques.pdf"
      },
      {
        "label": "Principles of Drug Addiction Treatment: A Research-Based Guide (3rd ed.) - Behavioral Therapies – NIDA",
        "url": "https://archives.nida.nih.gov/publications/principles-drug-addiction-treatment-research-based-guide-third-edition"
      }
    ]
  },
  "marijuana:minimal": {
    "nidaDrug": "Marijuana",
    "nidaRiskLevel": "Minimal",
    "displayTitle": "Cannabis Risk Level: Minimal Risk",
    "description": "Patients who report no past 12 months cannabis use are currently at minimal risk for adverse outcomes associated with cannabis use.\n\nNote: Those who report cannabis use in previous years but have not used in the past 12 months are at risk for relapse.",
    "suggestedActionIntro": "The suggested action for this risk level is to deliver a prevention message to continue abstinence.",
    "suggestedActions": [
      "For those who have never used cannabis reinforce abstinence.",
      "For those who report cannabis use in the previous years, give positive reinforcement to maintain abstinence for overall health benefits.",
      "This is especially relevant for young adults and patients with medical conditions that may be worsened by cannabis use.",
      "Personalize the prevention message as much as possible.",
      "For example: support recent abstinence, for patients with depression, discuss the link between cannabis use and depressive symptoms."
    ],
    "additionalResources": []
  },
  "marijuana:low": {
    "nidaDrug": "Marijuana",
    "nidaRiskLevel": "Low",
    "displayTitle": "Cannabis Use Risk Level: Undetermined Risk",
    "description": "Since the patient may have used cannabis during the past 12 months, they may still be at risk for adverse outcomes despite no use in the past 3 months and may meet DSM-5 criteria for Cannabis Use Disorder.\n\nNote: Patients who report no past 12 months cannabis use are currently at an undetermined risk for adverse outcomes. Those who report cannabis use in previous years but have not used in the past 12 months may be at risk for relapse or other complications.",
    "suggestedActionIntro": "The suggested action for a “no recent (i.e. no past 3 months) cannabis use” result is to deliver a prevention message to continue abstinence. Ask additional questions to determine use frequency and patterns in the previous time periods in order to better determine risk level.",
    "suggestedActions": [
      "Since the patient may have reported cannabis use in the past 12 months, consider exploring the severity of cannabis use through a clinical interview using the DSM-5 Cannabis Use Disorder criteria as a guide.",
      "Offer a referral for counseling or a support group to maintain abstinence.",
      "This is especially relevant for young adults and patients with medical conditions that may be worsened by cannabis use.",
      "Give positive reinforcement for abstinence.",
      "Personalize the prevention message as much as possible.",
      "For example: support recent abstinence, for patients with depression, discuss the link between cannabis use and depressive symptoms."
    ],
    "additionalResources": [
      {
        "label": "Prevention Resources – NIDA",
        "url": "https://www.drugabuse.gov/related-topics/prevention"
      },
      {
        "label": "A Comprehensive Approach to Drug Prevention – Office of National Drug Control Policy",
        "url": "https://obamawhitehouse.archives.gov/ondcp/prevention"
      }
    ]
  },
  "marijuana:moderate": {
    "nidaDrug": "Marijuana",
    "nidaRiskLevel": "Moderate",
    "displayTitle": "Cannabis Risk Level: Problem Use - Risk for Adverse Outcomes",
    "description": "Patients with this risk level are using cannabis in ways that can have important implications for their health and may meet DSM-5 criteria for Cannabis Use Disorder at a lower level of severity. They are at some risk for adverse outcomes associated with their cannabis use.",
    "suggestedActionIntro": "The suggested intervention for patients in the “problem use” group is to deliver a brief intervention.",
    "suggestedActions": [
      "Talk about health consequences.",
      "Tailor messages to the individual patient.",
      "Express concern and recommend quitting.",
      "Assess further for Cannabis Use Disorder (consider using the DSM-5 Cannabis Use Disorder criteria as a guide).",
      "Use the FRAMES components and motivational interviewing techniques (see references for specific resources) to encourage change.",
      "Make a specific plan, including strategies for reducing the health consequences of cannabis use.",
      "Review any prescribed medications to identify those that may increase the risk of sedation and impairment (opioids, benzodiazepines).",
      "Educate patient on risks associated with combining cannabis with alcohol or other drugs.",
      "Advise not to use cannabis and drive.",
      "Arrange follow-up."
    ],
    "additionalResources": [
      {
        "label": "DrugFacts – Drugged Driving – NIDA",
        "url": "https://nida.nih.gov/publications/drugfacts/drugged-driving"
      },
      {
        "label": "Cannabis Report – World Health Organization",
        "url": "https://www.who.int/teams/health-product-and-policy-standards/controlled-substances/who-review-of-cannabis-and-cannabis-related-substances"
      },
      {
        "label": "Screening, Brief Intervention & Referral to Treatment Training Manual – Yale School of Medicine",
        "url": "https://medicine.yale.edu/sbirt/implementation/tools/manuals/sbirt%20training%20manual_2012_100719_284_21902_v3.pdf"
      },
      {
        "label": "Behavioral Health Treatment Services Locator – SAMHSA",
        "url": "https://findtreatment.samhsa.gov/"
      },
      {
        "label": "Motivational Interviewing Skills Practice – NIDA",
        "url": "https://nida.nih.gov/blending-initiative/cme-ce-simulation"
      },
      {
        "label": "OARS Essential Communication Techniques – Oregon.gov",
        "url": "https://public.health.oregon.gov/HealthyPeopleFamilies/ReproductiveSexualHealth/Documents/edmat/OARSEssentialCommunicationTechniques.pdf"
      },
      {
        "label": "Principles of Drug Addiction Treatment: A Research-Based Guide (3rd ed.) - Behavioral Therapies – NIDA",
        "url": "https://archives.nida.nih.gov/publications/principles-drug-addiction-treatment-research-based-guide-third-edition"
      }
    ]
  },
  "marijuana:high": {
    "nidaDrug": "Marijuana",
    "nidaRiskLevel": "High",
    "displayTitle": "Cannabis Risk Level: High Risk for Cannabis Use Disorder",
    "description": "Patients with this result are at high risk for adverse outcomes related to cannabis use and are likely to meet DSM-5 criteria for a Cannabis Use Disorder.",
    "suggestedActionIntro": "The suggested intervention for this group is further assessment, and treatment for those who are found to have a Cannabis Use Disorder.",
    "suggestedActions": [
      "Assess further through a clinical interview.",
      "Questions from the DSM-5 Cannabis Use Disorder criteria can be used as a guide.",
      "Express concern and recommend cessation",
      "Use the FRAMES components and motivational interviewing techniques (see references for specific resources) to encourage engagement in treatment.",
      "Make a specific plan, including strategies for reducing the health consequences of cannabis use.",
      "Offer a referral to counseling or a treatment program for SUD and any co-occurring problems, such as depression, that may be impacting cannabis use.",
      "Review any prescribed medications to identify those that may increase the risk of sedation and impairment (opioids, benzodiazepines).",
      "Educate patient on risks associated with combining cannabis with alcohol or other drugs.",
      "Advise not to use cannabis and drive.",
      "Arrange follow-up."
    ],
    "additionalResources": [
      {
        "label": "DrugFacts – Drugged Driving – NIDA",
        "url": "https://nida.nih.gov/publications/drugfacts/drugged-driving"
      },
      {
        "label": "Cannabis Report – World Health Organization",
        "url": "https://www.who.int/teams/health-product-and-policy-standards/controlled-substances/who-review-of-cannabis-and-cannabis-related-substances"
      },
      {
        "label": "Screening, Brief Intervention & Referral to Treatment Training Manual – Yale School of Medicine",
        "url": "https://medicine.yale.edu/sbirt/implementation/tools/manuals/sbirt%20training%20manual_2012_100719_284_21902_v3.pdf"
      },
      {
        "label": "Behavioral Health Treatment Services Locator – SAMHSA",
        "url": "https://findtreatment.samhsa.gov/"
      },
      {
        "label": "Motivational Interviewing Skills Practice – NIDA",
        "url": "https://nida.nih.gov/blending-initiative/cme-ce-simulation"
      },
      {
        "label": "OARS Essential Communication Techniques – Oregon.gov",
        "url": "https://public.health.oregon.gov/HealthyPeopleFamilies/ReproductiveSexualHealth/Documents/edmat/OARSEssentialCommunicationTechniques.pdf"
      },
      {
        "label": "Principles of Drug Addiction Treatment: A Research-Based Guide (3rd ed.) - Behavioral Therapies – NIDA",
        "url": "https://archives.nida.nih.gov/publications/principles-drug-addiction-treatment-research-based-guide-third-edition"
      }
    ]
  },
  "heroin:minimal": {
    "nidaDrug": "Illicit Opioids",
    "nidaRiskLevel": "Minimal",
    "displayTitle": "Opioid Risk Level: Minimal Risk",
    "description": "Patients who report no past 12 months opioid use are currently at minimal risk for adverse outcomes associated with opioid use.\n\nNote: Those who report opioid use in previous years but have not used in the past 12 months are at risk for relapse.",
    "suggestedActionIntro": "The suggested action for this risk level is to deliver a prevention message to continue abstinence.",
    "suggestedActions": [
      "For those who have never used opioids, reinforce abstinence.",
      "For those who report opioid use in the previous years, give positive reinforcement to maintain abstinence for overall health benefits.",
      "Personalize the prevention message as much as possible.",
      "For example, support recent abstinence, identify the impact of opioid use on medical conditions, depression as a risk for relapse to opioid use, etc."
    ],
    "additionalResources": []
  },
  "heroin:low": {
    "nidaDrug": "Illicit Opioids",
    "nidaRiskLevel": "Low",
    "displayTitle": "Opioid Use Risk Level: Undetermined Risk",
    "description": "Since the patient may have used opioids during the past 12 months, they may still be at risk for adverse outcomes despite no use in the past 3 months and may meet DSM-5 criteria for Opioid Use Disorder.\n\nNote: Patients who report no past 12 months opioid use are currently at an undetermined risk for adverse outcomes. Those who report opioid use in previous years but have not used in the past 12 months may be at risk for relapse or other complications.",
    "suggestedActionIntro": "The suggested action for a “no recent (i.e. no past 3 months) opioid use” result is to give positive reinforcement to maintain abstinence. Ask additional questions to determine use frequency and patterns in the previous time periods in order to better determine risk level.",
    "suggestedActions": [
      "Since the patient may have reported opioid use in the past 12 months, consider exploring the severity of opioid use through a clinical interview using DSM-5 Opioid Use Disorder criteria as a guide.",
      "Personalize the prevention message as much as possible.",
      "For example: support recent abstinence, identify the impact of opioid use on medical conditions, depression as a risk for relapse to opioid use, etc.",
      "Offer a referral for counseling or a support group to maintain abstinence."
    ],
    "additionalResources": [
      {
        "label": "Prevention Resources – NIDA",
        "url": "https://www.drugabuse.gov/related-topics/prevention"
      },
      {
        "label": "A Comprehensive Approach to Drug Prevention – Office of National Drug Control Policy",
        "url": "https://obamawhitehouse.archives.gov/ondcp/prevention"
      },
      {
        "label": "Opioid Use Disorder Education Program – Harvard Medical School",
        "url": "https://hms.harvard.edu/news/redefining-opioid-education#:~:text=Developed%20by%20HMS%20with%20support,class%20provides%20eight%20CME%20credits."
      }
    ]
  },
  "heroin:moderate": {
    "nidaDrug": "Illicit Opioids",
    "nidaRiskLevel": "Moderate",
    "displayTitle": "Opioids Risk Level: Problem use - Risk for Adverse Outcomes",
    "description": "Patients with this risk level are using illicit opioids (for example: heroin and fentanyl) in ways that can have important implications for their health, and may meet DSM-5 criteria for Opioid Use Disorder at a lower level of severity. They are at some risk for adverse outcomes associated with their heroin use, including overdose.",
    "suggestedActionIntro": "The suggested intervention for patients in the “problem use” group is to explore the severity of problem use through a clinical interview using DSM-5 Opioid Use Disorder criteria as a guide.",
    "suggestedActions": [
      "Express concern through a brief intervention and recommend quitting.",
      "Use the FRAMES components and motivational interviewing techniques (see references for specific resources) to encourage change.",
      "Provide on-site counseling or a referral for off-site counseling and/or support group to complement medication treatment.",
      "Educate on overdose prevention and prescribe/provide naloxone.",
      "Assess and manage any co-occurring problems, such as pain and depression that may be impacting opioid use.",
      "Assess for Hepatitis-C and/or HIV infection risk, especially from injection use.",
      "Review any prescribed medications to identify those that may increase the risk of overdose (other opioids, benzodiazepines).",
      "Educate patient on risks associated with injecting stimulants with heroin and with combining heroin with alcohol or other drugs.",
      "Advise not to use opioids and drive.",
      "Arrange follow-up"
    ],
    "additionalResources": [
      {
        "label": "Prescribe to Prevent",
        "url": "http://prescribetoprevent.org/"
      },
      {
        "label": "Opioid Overdose Prevention Toolkit – SAMHSA",
        "url": "https://store.samhsa.gov/sites/default/files/opioid-use-disorder-facts.pdf"
      },
      {
        "label": "Buprenorphine",
        "url": "http://www.samhsa.gov/medication-assisted-treatment/treatment/buprenorphine"
      },
      {
        "label": "Naltrexone",
        "url": "http://www.samhsa.gov/medication-assisted-treatment/treatment/naltrexone"
      },
      {
        "label": "Review of Opioids and Treatment of Opioid Dependence",
        "url": "https://pubmed.ncbi.nlm.nih.gov/15764468/"
      },
      {
        "label": "Models of Buprenorphine Induction – PCSS",
        "url": "http://pcssmat.org/models-of-buprenorphine-induction/"
      },
      {
        "label": "Prescribing Naloxone to Patients for Overdose Reversal – PCSS",
        "url": "https://pcssnow.org/wp-content/uploads/2016/08/Prescribing-Nalxone-to-Patients-for-Overdose-Reversal.pdf"
      },
      {
        "label": "Pain and Addiction – PCSS",
        "url": "http://pcssmat.org/pain-and-addiction/"
      },
      {
        "label": "National Practice Guideline for the Use of Medications in the Treatment of Addiction Involving Opioid Use – ASAM",
        "url": "https://pubmed.ncbi.nlm.nih.gov/26406300/"
      },
      {
        "label": "Opioid Use Disorder Education Program – Harvard Medical School",
        "url": "https://hms.harvard.edu/news/redefining-opioid-education#:~:text=Developed%20by%20HMS%20with%20support,class%20provides%20eight%20CME%20credits."
      },
      {
        "label": "SAMHSA TIP 63: Medications for Opioid Use Disorder – SAMHSA",
        "url": "https://www.samhsa.gov/resource/ebp/tip-63-medications-opioid-use-disorder "
      },
      {
        "label": "Screening, Brief Intervention & Referral to Treatment Training Manual – Yale School of Medicine",
        "url": "https://medicine.yale.edu/sbirt/implementation/tools/manuals/sbirt%20training%20manual_2012_100719_284_21902_v3.pdf"
      },
      {
        "label": "Behavioral Health Treatment Services Locator – SAMHSA",
        "url": "https://findtreatment.samhsa.gov/"
      },
      {
        "label": "Motivational Interviewing Skills Practice – NIDA",
        "url": "https://nida.nih.gov/blending-initiative/cme-ce-simulation"
      },
      {
        "label": "OARS Essential Communication Techniques – Oregon.gov",
        "url": "https://public.health.oregon.gov/HealthyPeopleFamilies/ReproductiveSexualHealth/Documents/edmat/OARSEssentialCommunicationTechniques.pdf"
      },
      {
        "label": "Principles of Drug Addiction Treatment: A Research-Based Guide (3rd ed.) - Behavioral Therapies – NIDA",
        "url": "https://archives.nida.nih.gov/publications/principles-drug-addiction-treatment-research-based-guide-third-edition"
      }
    ]
  },
  "heroin:high": {
    "nidaDrug": "Illicit Opioids",
    "nidaRiskLevel": "High",
    "displayTitle": "Opioids Risk Level: High Risk for Opioid Use Disorder",
    "description": "Patients with this result are at high risk for adverse outcomes related to illicit opioid use (for example: heroin and fentanyl) and are highly likely to meet DSM-5 criteria for an Opioid Use Disorder.",
    "suggestedActionIntro": "The suggested intervention for this risk level is to confirm diagnosis through a clinical interview using the DSM-5 Opioid Use Disorder criteria as a guide.",
    "suggestedActions": [
      "Express concern and recommend cessation",
      "Use the FRAMES components and motivational interviewing techniques (see references for specific resources) to encourage engagement in treatment.",
      "Consider prescribing medications to treat moderate to severe Opioid Use Disorder.",
      "Office-based medication options include prescribing buprenorphine; and for patients who have achieved abstinence.",
      "If you do not or cannot prescribe medications at our office, either refer to an opioid treatment program (for methadone maintenance treatment) or to a buprenorphine prescriber (you may use SAMHSA Behavioral Health Treatment Services Locator).",
      "Provide on-site counseling or a referral for off-site counseling and/or support group to complement medical treatment.",
      "Educate on overdose prevention and prescribe/provide naloxone.",
      "Assess and manage any co-occurring problems, such as pain and depression, that may be impacting opioid use.",
      "Assess for Hepatitis-C and/or HIV infection risk, especially from injection use.",
      "Review any prescribed medications to identify those that may increase the risk of overdose (other opioids, benzodiazepines).",
      "Educate patient on risks associated with combining heroin with alcohol or other drugs.",
      "Advise not to use opioids and drive.",
      "Arrange follow-up."
    ],
    "additionalResources": [
      {
        "label": "Prescribe to Prevent",
        "url": "http://prescribetoprevent.org/"
      },
      {
        "label": "Opioid Overdose Prevention Toolkit – SAMHSA",
        "url": "https://store.samhsa.gov/sites/default/files/opioid-use-disorder-facts.pdf"
      },
      {
        "label": "Buprenorphine",
        "url": "http://www.samhsa.gov/medication-assisted-treatment/treatment/buprenorphine"
      },
      {
        "label": "Naltrexone",
        "url": "http://www.samhsa.gov/medication-assisted-treatment/treatment/naltrexone"
      },
      {
        "label": "Review of Opioids and Treatment of Opioid Dependence",
        "url": "https://pubmed.ncbi.nlm.nih.gov/15764468/"
      },
      {
        "label": "Models of Buprenorphine Induction – PCSS",
        "url": "http://pcssmat.org/models-of-buprenorphine-induction/"
      },
      {
        "label": "Prescribing Naloxone to Patients for Overdose Reversal – PCSS",
        "url": "https://pcssnow.org/wp-content/uploads/2016/08/Prescribing-Nalxone-to-Patients-for-Overdose-Reversal.pdf"
      },
      {
        "label": "Pain and Addiction – PCSS",
        "url": "http://pcssmat.org/pain-and-addiction/"
      },
      {
        "label": "National Practice Guideline for the Use of Medications in the Treatment of Addiction Involving Opioid Use – ASAM",
        "url": "https://pubmed.ncbi.nlm.nih.gov/26406300/"
      },
      {
        "label": "Opioid Use Disorder Education Program – Harvard Medical School",
        "url": "https://hms.harvard.edu/news/redefining-opioid-education#:~:text=Developed%20by%20HMS%20with%20support,class%20provides%20eight%20CME%20credits."
      },
      {
        "label": "SAMHSA TIP 63: Medications for Opioid Use Disorder – SAMHSA",
        "url": "https://www.samhsa.gov/resource/ebp/tip-63-medications-opioid-use-disorder "
      },
      {
        "label": "Screening, Brief Intervention & Referral to Treatment Training Manual – Yale School of Medicine",
        "url": "https://medicine.yale.edu/sbirt/implementation/tools/manuals/sbirt%20training%20manual_2012_100719_284_21902_v3.pdf"
      },
      {
        "label": "Behavioral Health Treatment Services Locator – SAMHSA",
        "url": "https://findtreatment.samhsa.gov/"
      },
      {
        "label": "Motivational Interviewing Skills Practice – NIDA",
        "url": "https://nida.nih.gov/blending-initiative/cme-ce-simulation"
      },
      {
        "label": "OARS Essential Communication Techniques – Oregon.gov",
        "url": "https://public.health.oregon.gov/HealthyPeopleFamilies/ReproductiveSexualHealth/Documents/edmat/OARSEssentialCommunicationTechniques.pdf"
      },
      {
        "label": "Principles of Drug Addiction Treatment: A Research-Based Guide (3rd ed.) - Behavioral Therapies – NIDA",
        "url": "https://archives.nida.nih.gov/publications/principles-drug-addiction-treatment-research-based-guide-third-edition"
      }
    ]
  },
  "opioid_rx:high": {
    "nidaDrug": "Opioids",
    "nidaRiskLevel": "High",
    "displayTitle": "Opioids Risk Level: High Risk for Opioid Use Disorder",
    "description": "Patients with this result are at high risk for adverse outcomes related to prescription opioid use (for example: Percocet, Oxycontin, etc.) and are highly likely to meet DSM-5 criteria for an Opioid Use Disorder.",
    "suggestedActionIntro": "The suggested intervention for this risk level is to confirm diagnosis through a clinical interview using the DSM-5 Opioid Use Disorder criteria as a guide.",
    "suggestedActions": [
      "Express concern and recommend cessation",
      "Use the FRAMES components and motivational interviewing techniques (see references for specific resources) to encourage engagement in treatment.",
      "Consider prescribing medications to treat moderate to severe opioid use disorder.",
      "Office-based medication options include prescribing buprenorphine; and for patients who have achieved abstinence, consider prescribing naltrexone for relapse prevention. If you do not or cannot prescribe medications at your office, either refer to an opioid treatment program (for methadone maintenance treatment) or to a buprenorphine prescriber (you may use SAMHSA Behavioral Health Treatment Services Locator).",
      "Provide on-site counseling or a referral for off-site counseling and/or support group to complement medication treatment.",
      "Educate on overdose prevention and prescribe/provide naloxone.",
      "Assess and manage any co-occurring problems, such as pain and depression, which may be impacting opioid use.",
      "Review any prescribed medications to identify those that may increase the risk of overdose (other opioids, benzodiazepines).",
      "Educate the patient about risks associated with combining opioids with alcohol or other drugs.",
      "In the case that a patient did not report heroin use, they may still be at risk of initiating illicit opioid use in the future due to cost and availability constraints of prescription opioids.",
      "Advise not to use opioids and drive.",
      "Arrange follow-up."
    ],
    "additionalResources": [
      {
        "label": "Prescribe to Prevent",
        "url": "http://prescribetoprevent.org/"
      },
      {
        "label": "Opioid Overdose Prevention Toolkit – SAMHSA",
        "url": "https://store.samhsa.gov/sites/default/files/opioid-use-disorder-facts.pdf"
      },
      {
        "label": "Buprenorphine",
        "url": "http://www.samhsa.gov/medication-assisted-treatment/treatment/buprenorphine"
      },
      {
        "label": "Naltrexone",
        "url": "http://www.samhsa.gov/medication-assisted-treatment/treatment/naltrexone"
      },
      {
        "label": "Review of Opioids and Treatment of Opioid Dependence",
        "url": "https://pubmed.ncbi.nlm.nih.gov/15764468/"
      },
      {
        "label": "Models of Buprenorphine Induction – PCSS",
        "url": "http://pcssmat.org/models-of-buprenorphine-induction/"
      },
      {
        "label": "Prescribing Naloxone to Patients for Overdose Reversal – PCSS",
        "url": "https://pcssnow.org/wp-content/uploads/2016/08/Prescribing-Nalxone-to-Patients-for-Overdose-Reversal.pdf"
      },
      {
        "label": "Pain and Addiction – PCSS",
        "url": "http://pcssmat.org/pain-and-addiction/"
      },
      {
        "label": "National Practice Guideline for the Use of Medications in the Treatment of Addiction Involving Opioid Use – ASAM",
        "url": "https://pubmed.ncbi.nlm.nih.gov/26406300/"
      },
      {
        "label": "Opioid Use Disorder Education Program – Harvard Medical School",
        "url": "https://hms.harvard.edu/news/redefining-opioid-education#:~:text=Developed%20by%20HMS%20with%20support,class%20provides%20eight%20CME%20credits."
      },
      {
        "label": "SAMHSA TIP 63: Medications for Opioid Use Disorder – SAMHSA",
        "url": "https://www.samhsa.gov/resource/ebp/tip-63-medications-opioid-use-disorder "
      },
      {
        "label": "Screening, Brief Intervention & Referral to Treatment Training Manual – Yale School of Medicine",
        "url": "https://medicine.yale.edu/sbirt/implementation/tools/manuals/sbirt%20training%20manual_2012_100719_284_21902_v3.pdf"
      },
      {
        "label": "Behavioral Health Treatment Services Locator – SAMHSA",
        "url": "https://findtreatment.samhsa.gov/"
      },
      {
        "label": "Motivational Interviewing Skills Practice – NIDA",
        "url": "https://nida.nih.gov/blending-initiative/cme-ce-simulation"
      },
      {
        "label": "OARS Essential Communication Techniques – Oregon.gov",
        "url": "https://public.health.oregon.gov/HealthyPeopleFamilies/ReproductiveSexualHealth/Documents/edmat/OARSEssentialCommunicationTechniques.pdf"
      },
      {
        "label": "Principles of Drug Addiction Treatment: A Research-Based Guide (3rd ed.) - Behavioral Therapies – NIDA",
        "url": "https://archives.nida.nih.gov/publications/principles-drug-addiction-treatment-research-based-guide-third-edition"
      }
    ]
  },
  "opioid_rx:minimal": {
    "nidaDrug": "Opioids",
    "nidaRiskLevel": "Minimal",
    "displayTitle": "Opioid Risk Level: Minimal Risk",
    "description": "Patients who report no past 12 months opioid use are currently at minimal risk for adverse outcomes associated with opioid use.\n\nNote: Those who report opioid use in previous years but have not used in the past 12 months are at risk for relapse.",
    "suggestedActionIntro": "The suggested action for this risk level is to deliver a prevention message to continue abstinence.",
    "suggestedActions": [
      "For those who have never used opioids, reinforce abstinence.",
      "For those who report opioid use in the previous years, give positive reinforcement to maintain abstinence for overall health benefits.",
      "Personalize the prevention message as much as possible.",
      "For example, support recent abstinence, identify the impact of opioid use on medical conditions, depression as a risk for relapse to opioid use, etc."
    ],
    "additionalResources": []
  },
  "opioid_rx:moderate": {
    "nidaDrug": "Opioids",
    "nidaRiskLevel": "Moderate",
    "displayTitle": "Opioids Risk Level: Problem use - Risk for Adverse Outcomes",
    "description": "Patients with this risk level are using prescription opioids (for example: Percocet, Oxycontin etc.) in ways that can have important implications for their health and may meet DSM-5 criteria for Opioid Use Disorder at a lower level of severity. They are at risk for adverse outcomes associated with their opioid use.",
    "suggestedActionIntro": "The suggested intervention for patients in the “problem use” group is to explore the severity of problem use through a clinical interview using DSM-5 Opioid Use Disorder criteria as a guide.",
    "suggestedActions": [
      "Express concern through a brief intervention and recommend quitting.",
      "Use the FRAMES components and motivational interviewing techniques (see references for specific resources) to encourage change.",
      "Provide on-site counseling or a referral for off-site counseling and/or support group to complement medication treatment.",
      "Educate on overdose prevention and prescribe/provide naloxone.",
      "Assess and manage any co-occurring problems, such as pain and depression that may be impacting opioid use.",
      "Review any prescribed medications to identify those that may increase the risk of overdose (other opioids, benzodiazepines).",
      "Educate the patient about risks associated with combining opioids with alcohol or other drugs.",
      "In the case that a patient did not report heroin use, they may still be at risk of initiating illicit opioid use in the future due to cost and availability constraints of prescription opioids.",
      "Advise not to use opioids and drive.",
      "Arrange follow-up."
    ],
    "additionalResources": [
      {
        "label": "Prescribe to Prevent",
        "url": "http://prescribetoprevent.org/"
      },
      {
        "label": "Opioid Overdose Prevention Toolkit – SAMHSA",
        "url": "https://store.samhsa.gov/sites/default/files/opioid-use-disorder-facts.pdf"
      },
      {
        "label": "Providers' Clinical Support System For Opioid Therapies – PCSS",
        "url": "http://pcss-o.org/"
      },
      {
        "label": "Review of Opioids and Treatment of Opioid Dependence – PCSS",
        "url": "https://pubmed.ncbi.nlm.nih.gov/15764468/"
      },
      {
        "label": "Opioid Use Disorder Education Program – Harvard Medical School",
        "url": "https://hms.harvard.edu/news/redefining-opioid-education#:~:text=Developed%20by%20HMS%20with%20support,class%20provides%20eight%20CME%20credits."
      },
      {
        "label": "SAMHSA TIP 63: Medications for Opioid Use Disorder – SAMHSA",
        "url": "https://www.samhsa.gov/resource/ebp/tip-63-medications-opioid-use-disorder "
      },
      {
        "label": "Screening, Brief Intervention & Referral to Treatment Training Manual – Yale School of Medicine",
        "url": "https://medicine.yale.edu/sbirt/implementation/tools/manuals/sbirt%20training%20manual_2012_100719_284_21902_v3.pdf"
      },
      {
        "label": "Behavioral Health Treatment Services Locator – SAMHSA",
        "url": "https://findtreatment.samhsa.gov/"
      },
      {
        "label": "Motivational Interviewing Skills Practice – NIDA",
        "url": "https://nida.nih.gov/blending-initiative/cme-ce-simulation"
      },
      {
        "label": "OARS Essential Communication Techniques – Oregon.gov",
        "url": "https://public.health.oregon.gov/HealthyPeopleFamilies/ReproductiveSexualHealth/Documents/edmat/OARSEssentialCommunicationTechniques.pdf"
      },
      {
        "label": "Principles of Drug Addiction Treatment: A Research-Based Guide (3rd ed.) - Behavioral Therapies – NIDA",
        "url": "https://archives.nida.nih.gov/publications/principles-drug-addiction-treatment-research-based-guide-third-edition"
      }
    ]
  },
  "opioid_rx:low": {
    "nidaDrug": "Opioids",
    "nidaRiskLevel": "Low",
    "displayTitle": "Opioid Use Risk Level: Undetermined Risk",
    "description": "Since the patient may have used opioids during the past 12 months, they may still be at risk for adverse outcomes despite no use in the past 3 months and may meet DSM-5 criteria for Opioid Use Disorder.\n\nNote: Patients who report no past 12 months opioid use are currently at an undetermined risk for adverse outcomes. Those who report opioid use in previous years but have not used in the past 12 months may be at risk for relapse or other complications.",
    "suggestedActionIntro": "The suggested action for a “no recent (i.e. no past 3 months) opioid use” result is to give positive reinforcement to maintain abstinence. Ask additional questions to determine use frequency and patterns in the previous time periods in order to better determine risk level.",
    "suggestedActions": [
      "Since the patient may have reported opioid use in the past 12 months, consider exploring the severity of opioid use through a clinical interview using DSM-5 Opioid Use Disorder criteria as a guide.",
      "Personalize the prevention message as much as possible.",
      "For example: support recent abstinence, identify the impact of opioid use on medical conditions, depression as a risk for relapse to opioid use, etc.",
      "Offer a referral for counseling or a support group to maintain abstinence."
    ],
    "additionalResources": [
      {
        "label": "Opioid Overdose Prevention Toolkit – SAMHSA",
        "url": "https://store.samhsa.gov/sites/default/files/opioid-use-disorder-facts.pdf"
      },
      {
        "label": "Buprenorphine",
        "url": "http://www.samhsa.gov/medication-assisted-treatment/treatment/buprenorphine"
      },
      {
        "label": "Naltrexone",
        "url": "http://www.samhsa.gov/medication-assisted-treatment/treatment/naltrexone"
      },
      {
        "label": "Prevention Resources – NIDA",
        "url": "https://www.drugabuse.gov/related-topics/prevention"
      },
      {
        "label": "A Comprehensive Approach to Drug Prevention – Office of National Drug Control Policy",
        "url": "https://obamawhitehouse.archives.gov/ondcp/prevention"
      },
      {
        "label": "Opioid Use Disorder Education Program – Harvard Medical School",
        "url": "https://hms.harvard.edu/news/redefining-opioid-education#:~:text=Developed%20by%20HMS%20with%20support,class%20provides%20eight%20CME%20credits."
      }
    ]
  },
  "other_recreational:minimal": {
    "nidaDrug": "Other Drugs",
    "nidaRiskLevel": "Minimal",
    "displayTitle": "Other Substance Risk Level: Minimal Risk",
    "description": "Patients who report no past 12 months use of illegal or recreational drugs not otherwise included in this tool (for example: ecstasy, Molly, GHB, poppers, LSD, mushrooms, special K, bath salts, synthetic marijuana (\"spice\"), whip its, etc.) are currently at minimal risk for adverse outcomes associated with their use.\n\nNote: Those who report the use of such drugs in previous years but have not used in the past 12 months are at risk for relapse.",
    "suggestedActionIntro": "The suggested action for this risk level is to deliver a prevention message to continue abstinence. This is especially relevant for young adults and patients with medication conditions that may be worsened by such drug use.",
    "suggestedActions": [
      "For those who have never used the illegal or recreational drugs not otherwise included in this tool, reinforce abstinence.",
      "For those who report use of such drugs in the previous years, give positive reinforcement to maintain abstinence for overall health benefits.",
      "Personalize the prevention message as much as possible.",
      "For example: support recent abstinence and identify the use of such drugs on medical and mental health conditions."
    ],
    "additionalResources": []
  },
  "other_recreational:moderate": {
    "nidaDrug": "Other Drugs",
    "nidaRiskLevel": "Moderate",
    "displayTitle": "Other Substance Risk Level: Problem Use - Risk for Adverse Outcomes",
    "description": "Patients with this risk level are using illegal or recreational drugs not otherwise included in this tool (for example: ecstasy, Molly, GHB, poppers, LSD, mushrooms, special K, bath salts, synthetic marijuana (\"spice\"), whip its, etc.) in ways that can have important implications for their health and may meet DSM-5 criteria for Substance Use Disorder at a lower level of severity. They are at risk for adverse outcomes associated with such drug use.",
    "suggestedActionIntro": "The suggested intervention for patients in the “problem use” group is to explore the severity of the problem use through a clinical interview using DSM-5 Substance Use Disorder criteria as a guide.",
    "suggestedActions": [
      "Express concern through a brief intervention and recommend cessation.",
      "Use the FRAMES components and motivational interviewing techniques (see references for specific resources) to encourage change.",
      "Provide on-site counseling or referral for off-site counseling and/or support group to complement medication treatment.",
      "Arrange follow-up."
    ],
    "additionalResources": [
      {
        "label": "Screening, Brief Intervention & Referral to Treatment Training Manual – Yale School of Medicine",
        "url": "https://medicine.yale.edu/sbirt/implementation/tools/manuals/sbirt%20training%20manual_2012_100719_284_21902_v3.pdf"
      },
      {
        "label": "Behavioral Health Treatment Services Locator – SAMHSA",
        "url": "https://findtreatment.samhsa.gov/"
      },
      {
        "label": "Motivational Interviewing Skills Practice – NIDA",
        "url": "https://nida.nih.gov/blending-initiative/cme-ce-simulation"
      },
      {
        "label": "OARS Essential Communication Techniques – Oregon.gov",
        "url": "https://public.health.oregon.gov/HealthyPeopleFamilies/ReproductiveSexualHealth/Documents/edmat/OARSEssentialCommunicationTechniques.pdf"
      }
    ]
  },
  "other_recreational:low": {
    "nidaDrug": "Other Drugs",
    "nidaRiskLevel": "Low",
    "displayTitle": "Other Substance Risk Level: Undetermined Risk",
    "description": "The patient reports no use of illegal or recreational drugs not otherwise included in this tool (for example: ecstasy, Molly, GHB, poppers, LSD, mushrooms, special K, bath salts, synthetic marijuana (\"spice\"), whip its, etc.) in the past 3 months, but prior use is uncertain. You are encouraged to explore further his/her use patterns to better determine risk level.\n\nNote: Those who report use of such drugs in previous years but have not used in the past 12 months may be at risk for relapse or other complications.",
    "suggestedActionIntro": "Ask additional questions to determine use frequency and patterns in the previous time periods in order to better determine risk level. For those who report no use in the past 12 months, we suggest you deliver a prevention message to continue abstinence. For those who report \"no recent (i.e. no past 3 months) illegal or recreational drug use\" but may have used previously, deliver a prevention message to continue abstinence. This is especially relevant for young adults and patients with medical conditions that may be worsened by such drug use.",
    "suggestedActions": [
      "Give positive reinforcement for abstinence.",
      "Personalize the prevention message as much as possible.",
      "For example: support recent abstinence and identify the use of such drugs on medical and mental health conditions."
    ],
    "additionalResources": []
  },
  "sedative_rx:low": {
    "nidaDrug": "Sedatives",
    "nidaRiskLevel": "Low",
    "displayTitle": "Sedative Use Risk Level: Undetermined Risk",
    "description": "Since the patient may have used sedatives during the past 12 months, they may still be at risk for adverse outcomes despite no use in the past 3 months and may meet DSM-5 criteria for Sedative Use Disorder.\n\nNote: Patients who report no past 12 months sedative use are currently at an undetermined risk for adverse outcomes associated with sedative use. Those who report sedative use in previous years but have not used in the past 12 months may be at risk for relapse or other complications.",
    "suggestedActionIntro": "The recommended action for a “no recent (i.e. no past 3 months) sedative use” result is to deliver a prevention message to continue abstinence. This is especially relevant for young adults and patients with medical conditions that may be worsened by sedative use. Ask additional questions to determine use frequency and patterns in the previous time periods in order to better determine risk level.",
    "suggestedActions": [
      "Give positive reinforcement for abstinence.",
      "Personalize the prevention message as much as possible.",
      "For example: support recent abstinence for patients with depression, discuss the link between substance use and depressive symptoms."
    ],
    "additionalResources": [
      {
        "label": "Prevention Resources – NIDA",
        "url": "https://www.drugabuse.gov/related-topics/prevention"
      },
      {
        "label": "A Comprehensive Approach to Drug Prevention – Office of National Drug Control Policy",
        "url": "https://obamawhitehouse.archives.gov/ondcp/prevention"
      }
    ]
  },
  "sedative_rx:minimal": {
    "nidaDrug": "Sedatives",
    "nidaRiskLevel": "Minimal",
    "displayTitle": "Sedative Risk Level: Minimal Risk",
    "description": "Patients who report no past 12 months sedative use are currently at minimal risk for adverse outcomes associated with sedative use.\n\nNote: Those who report sedative use in previous years but have not used in the past 12 years are at risk for relapse.",
    "suggestedActionIntro": "The suggested action for this risk level is to deliver a prevention message to continue abstinence. This is especially relevant for young adults and patients with medical conditions that may be worsened by sedative use.",
    "suggestedActions": [
      "For those who have never used sedatives reinforce abstinence.",
      "For those who report sedative use in the previous years, give positive reinforcement to maintain abstinence for overall health benefits.",
      "Personalize the prevention message as much as possible.",
      "For example: support recent abstinence for patients with depression, discuss the link between sedative use and depressive symptoms."
    ],
    "additionalResources": []
  },
  "sedative_rx:moderate": {
    "nidaDrug": "Sedatives",
    "nidaRiskLevel": "Moderate",
    "displayTitle": "Sedative Risk Level: Problem Use - Risk for Adverse Outcomes",
    "description": "Patients with this risk level are using sedatives (for example: Xanax, Ativan, Klonopin, etc.) in ways that can have important implications for their health and may meet DSM-5 criteria for Sedative Use Disorder at a lower level of severity. They are at some risk for adverse outcomes associated with their sedative use.",
    "suggestedActionIntro": "The recommended intervention for patients in the “problem use” group is to deliver a brief intervention.",
    "suggestedActions": [
      "Talk about health consequences.",
      "Tailor messages to the individual patient.",
      "Express concern and recommend quitting.",
      "Assess further for Sedative Use Disorder using a clinical interview (consider using the DSM-5 Sedative Use Disorder criteria as a guide).",
      "Use the FRAMES components and motivational interviewing techniques (see references for specific resources) to encourage change.",
      "Make a specific plan, including strategies for reducing health consequences of sedative use.",
      "Review any prescribed medications to identify those that may increase the risk of overdose (opioids, other benzodiazepines).",
      "Educate patient on overdose prevention and on risks associated with combining benzodiazepine with alcohol or other drugs.",
      "Advise not to use sedatives and drive.",
      "Arrange follow-up."
    ],
    "additionalResources": [
      {
        "label": "Screening, Brief Intervention & Referral to Treatment Training Manual – Yale School of Medicine",
        "url": "https://medicine.yale.edu/sbirt/implementation/tools/manuals/sbirt%20training%20manual_2012_100719_284_21902_v3.pdf"
      },
      {
        "label": "Behavioral Health Treatment Services Locator – SAMHSA",
        "url": "https://findtreatment.samhsa.gov/"
      },
      {
        "label": "Motivational Interviewing Skills Practice – NIDA",
        "url": "https://nida.nih.gov/blending-initiative/cme-ce-simulation"
      },
      {
        "label": "OARS Essential Communication Techniques – Oregon.gov",
        "url": "https://public.health.oregon.gov/HealthyPeopleFamilies/ReproductiveSexualHealth/Documents/edmat/OARSEssentialCommunicationTechniques.pdf"
      },
      {
        "label": "Principles of Drug Addiction Treatment: A Research-Based Guide (3rd ed.) - Behavioral Therapies – NIDA",
        "url": "https://archives.nida.nih.gov/publications/principles-drug-addiction-treatment-research-based-guide-third-edition"
      }
    ]
  },
  "sedative_rx:high": {
    "nidaDrug": "Sedatives",
    "nidaRiskLevel": "High",
    "displayTitle": "Sedatives Risk Level: High Risk for Sedative Use Disorder",
    "description": "Patients with this result are at high risk for adverse outcomes related to sedative use (for example: Xanax, Ativan, Klonopin, etc.) and are likely to meet DSM-5 criteria for Sedative Use Disorder.",
    "suggestedActionIntro": "The suggested intervention for this group is further assessment, and treatment for those who are found to have Sedative Use Disorder.",
    "suggestedActions": [
      "Assess further through a clinical interview.",
      "Questions from the DSM-5 Sedative Use Disorder criteria can be used as a guide.",
      "Express concern and recommend cessation.",
      "Use the FRAMES components and motivational interviewing techniques (see references for specific resources) to encourage engagement in treatment.",
      "Make a specific plan, including strategies for reducing health consequences of sedative use.",
      "Offer a referral to counseling or a treatment program for substance use disorder and any co-occurring problems, such as depression, that may be driving substance use.",
      "For patients who are ready to quit, assess risk for withdrawal, and link to detoxification treatment as indicated.",
      "Review any prescribed medications to identify those that may increase the risk of overdose (opioids, other benzodiazepines).",
      "Educate patient on overdose prevention and on risks associated with combining benzodiazepine with alcohol or other drugs.",
      "Advise not to use sedatives and drive.",
      "Arrange follow-up."
    ],
    "additionalResources": [
      {
        "label": "Screening, Brief Intervention & Referral to Treatment Training Manual – Yale School of Medicine",
        "url": "https://medicine.yale.edu/sbirt/implementation/tools/manuals/sbirt%20training%20manual_2012_100719_284_21902_v3.pdf"
      },
      {
        "label": "Behavioral Health Treatment Services Locator – SAMHSA",
        "url": "https://findtreatment.samhsa.gov/"
      },
      {
        "label": "Brief Intervention & Referral to Treatment Training Manual – Yale School of Medicine",
        "url": "https://medicine.yale.edu/sbirt/curriculum/manuals/SBIRT%20training%20manual_2012_100719_284_13471_v3.pdf"
      },
      {
        "label": "Motivational Interviewing Skills Practice – NIDA",
        "url": "https://nida.nih.gov/blending-initiative/cme-ce-simulation"
      },
      {
        "label": "OARS Essential Communication Techniques – Oregon.gov",
        "url": "https://public.health.oregon.gov/HealthyPeopleFamilies/ReproductiveSexualHealth/Documents/edmat/OARSEssentialCommunicationTechniques.pdf"
      },
      {
        "label": "Detoxification and Substance Abuse Treatment – SAMHSA",
        "url": "https://nida.nih.gov/sites/default/files/samhsa_detoxification_and_substance_abuse_treatment.pdf"
      },
      {
        "label": "Principles of Drug Addiction Treatment: A Research-Based Guide (3rd ed.) - Behavioral Therapies – NIDA",
        "url": "https://archives.nida.nih.gov/publications/principles-drug-addiction-treatment-research-based-guide-third-edition"
      }
    ]
  },
  "stimulant_rx:minimal": {
    "nidaDrug": "Prescription Stimulants",
    "nidaRiskLevel": "Minimal",
    "displayTitle": "Stimulant Risk Level:  Minimal Risk",
    "description": "Patients who report no past 12 months stimulant use are currently at minimal risk for adverse outcomes associated with stimulant use.\n\nNote: Those who report stimulant use in previous years but have not used in the past 12 months are at risk for relapse.",
    "suggestedActionIntro": "The suggested action for this risk level is to deliver a prevention message to continue abstinence. This is especially relevant for young adults and patients with medical conditions that may be worsened by stimulant use.",
    "suggestedActions": [
      "For those who have never used stimulants reinforce abstinence.",
      "For those who report stimulant use in the previous years, give positive reinforcement to maintain abstinence for overall health benefits.",
      "Personalize the prevention message as much as possible.",
      "For example: support recent abstinence for patients with depression, discuss the link between stimulant use and depressive symptoms."
    ],
    "additionalResources": []
  },
  "stimulant_rx:high": {
    "nidaDrug": "Prescription Stimulants",
    "nidaRiskLevel": "High",
    "displayTitle": "Stimulant Risk Level: High Risk for Stimulant Use Disorder",
    "description": "Patients with this result are at high risk for adverse outcomes related to prescription stimulant use (for example: methylphenidate) and are likely to meet DSM-5 criteria for a Stimulant Use Disorder.",
    "suggestedActionIntro": "The suggested intervention for this group is further assessment and treatment for those who are found to have a Stimulant Use Disorder.",
    "suggestedActions": [
      "Assess further through a clinical interview.",
      "Questions from the DSM-5 Stimulant Use Disorder criteria can be used as a guide.",
      "Express concern and recommend cessation.",
      "Use the FRAMES components and motivational interviewing techniques (see references for specific resources) to encourage engagement in treatment.",
      "Make a specific plan, including strategies for reducing health consequences of substance use.",
      "Offer a referral to counseling or a treatment program for SUD and any co-occurring problems, such as depression, that may be driving substance use.",
      "Review any prescribed medications to identify those that may be affected by other substance use.",
      "When applicable, address the risks of diversion, non-medical use, and misuse of prescription stimulants.",
      "Educate patient on risks associated with using stimulants with heroin or combining stimulants with alcohol or other drugs.",
      "Advise not to use drugs and drive.",
      "Arrange follow-up."
    ],
    "additionalResources": [
      {
        "label": "NIDA DrugFacts: Stimulant ADHD Medications: Methylphenidate and Amphetamines",
        "url": "https://nida.nih.gov/publications/drugfacts/stimulant-adhd-medications-methylphenidate-amphetamines"
      },
      {
        "label": "Screening, Brief Intervention & Referral to Treatment Training Manual – Yale School of Medicine",
        "url": "https://medicine.yale.edu/sbirt/implementation/tools/manuals/sbirt%20training%20manual_2012_100719_284_21902_v3.pdf"
      },
      {
        "label": "Behavioral Health Treatment Services Locator – SAMHSA",
        "url": "https://findtreatment.samhsa.gov/"
      },
      {
        "label": "Motivational Interviewing Skills Practice – NIDA",
        "url": "https://nida.nih.gov/blending-initiative/cme-ce-simulation"
      },
      {
        "label": "OARS Essential Communication Techniques – Oregon.gov",
        "url": "https://public.health.oregon.gov/HealthyPeopleFamilies/ReproductiveSexualHealth/Documents/edmat/OARSEssentialCommunicationTechniques.pdf"
      },
      {
        "label": "Principles of Drug Addiction Treatment: A Research-Based Guide (3rd ed.) - Behavioral Therapies – NIDA",
        "url": "https://archives.nida.nih.gov/publications/principles-drug-addiction-treatment-research-based-guide-third-edition"
      }
    ]
  },
  "stimulant_rx:moderate": {
    "nidaDrug": "Prescription Stimulants",
    "nidaRiskLevel": "Moderate",
    "displayTitle": "Stimulant Risk Level: Problem Use - Risk for Adverse Outcomes",
    "description": "Patients with this risk level are using prescription stimulants (for example: methylphenidate) in ways that can have important implications for their health and may meet DSM-5 criteria for Stimulant Use Disorder at a lower level of severity. They are at some risk for adverse outcomes associated with stimulant use.",
    "suggestedActionIntro": "The suggested intervention for patients with “problem use” of these substances is to deliver a brief intervention.",
    "suggestedActions": [
      "Talk about health consequences.",
      "Tailor messages to the individual patient.",
      "Assess further for Stimulant Use Disorder using a clinical interview (consider using the DSM-5 Stimulant Use Disorder criteria as a guide).",
      "Express concern and recommend cessation.",
      "Use the FRAMES components and motivational interviewing techniques (see references for specific resources) to encourage change.",
      "Make a specific plan, including strategies for reducing health consequences of substance use.",
      "Address the risks of diversion, non-medical use, and misuse of prescription stimulants.",
      "Educate patient on risks associated with using stimulants with heroin and with combining stimulants with alcohol or other drugs.",
      "Advise not to use drugs and drive.",
      "Arrange follow-up."
    ],
    "additionalResources": [
      {
        "label": "NIDA DrugFacts: Stimulant ADHD Medications: Methylphenidate and Amphetamines",
        "url": "https://www.drugabuse.gov/publications/drugfacts/stimulant-adhd-medications-methylphenidate-amphetamines"
      },
      {
        "label": "Screening, Brief Intervention & Referral to Treatment Training Manual – Yale School of Medicine",
        "url": "https://medicine.yale.edu/sbirt/implementation/tools/manuals/sbirt%20training%20manual_2012_100719_284_21902_v3.pdf"
      },
      {
        "label": "Behavioral Health Treatment Services Locator – SAMHSA",
        "url": "https://findtreatment.samhsa.gov/"
      },
      {
        "label": "Motivational Interviewing Skills Practice – NIDA",
        "url": "https://nida.nih.gov/blending-initiative/cme-ce-simulation"
      },
      {
        "label": "OARS Essential Communication Techniques – Oregon.gov",
        "url": "https://public.health.oregon.gov/HealthyPeopleFamilies/ReproductiveSexualHealth/Documents/edmat/OARSEssentialCommunicationTechniques.pdf"
      },
      {
        "label": "Principles of Drug Addiction Treatment: A Research-Based Guide (3rd ed.) - Behavioral Therapies – NIDA",
        "url": "https://archives.nida.nih.gov/publications/principles-drug-addiction-treatment-research-based-guide-third-edition"
      }
    ]
  },
  "cocaine_meth:low": {
    "nidaDrug": "Illicit Stimulants",
    "nidaRiskLevel": "Low",
    "displayTitle": "Stimulant Risk Level: Undetermined Risk",
    "description": "Since the patient may have used stimulants during the past 12 months, they may still be at risk for adverse outcomes despite no use in the past 3 months and may meet DSM-5 criteria for Stimulant Use Disorder.\n\nNote: Patients who report no past 12 months stimulant use are currently at an undetermined risk for adverse outcomes associated with stimulant use. Those who report stimulant use in previous years but have not used in the past 12 months may be at risk for relapse or other complications.",
    "suggestedActionIntro": "The suggested action for a “no recent (i.e. no past 3 months) stimulant use” result is to deliver a prevention message to continue abstinence. This is especially relevant for young adults and patients with medical conditions that may be worsened by stimulant use. Ask additional questions to determine use frequency and patterns in the previous time periods in order to better determine risk level.",
    "suggestedActions": [
      "Give positive reinforcement for abstinence.",
      "Personalize the prevention message as much as possible.",
      "For example: support recent abstinence for patients with depression, discuss the link between substance use and depressive symptoms."
    ],
    "additionalResources": [
      {
        "label": "Prevention Resources – NIDA",
        "url": "https://www.drugabuse.gov/related-topics/prevention"
      },
      {
        "label": "A Comprehensive Approach to Drug Prevention – Office of National Drug Control Policy",
        "url": "https://obamawhitehouse.archives.gov/ondcp/prevention"
      }
    ]
  },
  "cocaine_meth:moderate": {
    "nidaDrug": "Illicit Stimulants",
    "nidaRiskLevel": "Moderate",
    "displayTitle": "Stimulant Risk Level: Problem Use - Risk for Adverse Outcomes",
    "description": "Patients with this risk level are using stimulants (for example: cocaine, crack, and methamphetamines, etc.) in ways that can have important implications for their health, and may meet DSM-5 criteria for Stimulant Use Disorder at a lower level of severity. They are at some risk for adverse outcomes associated with stimulant use.",
    "suggestedActionIntro": "The suggested intervention for patients with “problem use” of these substances is to deliver a brief intervention.",
    "suggestedActions": [
      "Talk about health consequences.",
      "Tailor messages to the individual patient.",
      "Assess further for Stimulant Use Disorder using a clinical interview (consider using the DSM-5 Stimulant Use Disorder criteria as a guide).",
      "Express concern and recommend cessation.",
      "Use the FRAMES components and motivational interviewing techniques (see references for specific resources) to encourage change.",
      "Make a specific plan, including strategies for reducing health consequences of substance use.",
      "Assess for Hepatitis-C and/or HIV infection risk, especially from injection use.",
      "Educate patient on risks associated with injecting stimulants with heroin or otherwise combining stimulants with alcohol or other drugs.",
      "Advise not to use drugs and drive.",
      "Arrange follow-up."
    ],
    "additionalResources": [
      {
        "label": "NIDA DrugFacts: Stimulant ADHD Medications: Methylphenidate and Amphetamines",
        "url": "https://www.drugabuse.gov/publications/drugfacts/stimulant-adhd-medications-methylphenidate-amphetamines"
      },
      {
        "label": "Screening, Brief Intervention & Referral to Treatment Training Manual – Yale School of Medicine",
        "url": "https://medicine.yale.edu/sbirt/implementation/tools/manuals/sbirt%20training%20manual_2012_100719_284_21902_v3.pdf"
      },
      {
        "label": "Behavioral Health Treatment Services Locator – SAMHSA",
        "url": "https://findtreatment.samhsa.gov/"
      },
      {
        "label": "Motivational Interviewing Skills Practice – NIDA",
        "url": "https://nida.nih.gov/blending-initiative/cme-ce-simulation"
      },
      {
        "label": "OARS Essential Communication Techniques – Oregon.gov",
        "url": "https://public.health.oregon.gov/HealthyPeopleFamilies/ReproductiveSexualHealth/Documents/edmat/OARSEssentialCommunicationTechniques.pdf"
      },
      {
        "label": "Principles of Drug Addiction Treatment: A Research-Based Guide (3rd ed.) - Behavioral Therapies – NIDA",
        "url": "https://archives.nida.nih.gov/publications/principles-drug-addiction-treatment-research-based-guide-third-edition"
      }
    ]
  },
  "cocaine_meth:high": {
    "nidaDrug": "Illicit Stimulants",
    "nidaRiskLevel": "High",
    "displayTitle": "Stimulant Risk Level: High Risk for Stimulant Use Disorder",
    "description": "Patients with this result are at high risk for adverse outcomes related to stimulant use (for example: cocaine, crack, methamphetamine, etc.) and are likely to meet DSM-5 criteria for a Stimulant Use Disorder.",
    "suggestedActionIntro": "The suggested intervention for this group is further assessment, and treatment for those who are found to have a Stimulant Use Disorder.",
    "suggestedActions": [
      "Assess further through a clinical interview",
      "Questions from the DSM-5 Stimulant Use Disorder criteria can be used as a guide.",
      "Express concern and recommend cessation.",
      "Use the FRAMES components and motivational interviewing techniques (see references for specific resources) to encourage engagement in treatment.",
      "Make a specific plan, including strategies for reducing health consequences of substance use.",
      "Assess for Hepatitis-C and/or HIV infection risk, especially from injection use.",
      "Offer a referral to counseling or a treatment program for SUD and any co-occurring problems, such as depression, that may be driving substance use. Review any prescribed medications to identify those that may be affected by other substance use.",
      "Educate patient on risks associated with injecting stimulants with heroin or otherwise combining stimulants with alcohol or other drugs.",
      "Advise not to use drugs and drive.",
      "Arrange follow-up."
    ],
    "additionalResources": [
      {
        "label": "NIDA DrugFacts: Stimulant ADHD Medications: Methylphenidate and Amphetamines",
        "url": "https://nida.nih.gov/publications/drugfacts/stimulant-adhd-medications-methylphenidate-amphetamines"
      },
      {
        "label": "Screening, Brief Intervention & Referral to Treatment Training Manual – Yale School of Medicine",
        "url": "https://medicine.yale.edu/sbirt/implementation/tools/manuals/sbirt%20training%20manual_2012_100719_284_21902_v3.pdf"
      },
      {
        "label": "Behavioral Health Treatment Services Locator – SAMHSA",
        "url": "https://findtreatment.samhsa.gov/"
      },
      {
        "label": "Motivational Interviewing Skills Practice – NIDA",
        "url": "https://nida.nih.gov/blending-initiative/cme-ce-simulation"
      },
      {
        "label": "OARS Essential Communication Techniques – Oregon.gov",
        "url": "https://public.health.oregon.gov/HealthyPeopleFamilies/ReproductiveSexualHealth/Documents/edmat/OARSEssentialCommunicationTechniques.pdf"
      },
      {
        "label": "Principles of Drug Addiction Treatment: A Research-Based Guide (3rd ed.) - Behavioral Therapies – NIDA",
        "url": "https://archives.nida.nih.gov/publications/principles-drug-addiction-treatment-research-based-guide-third-edition"
      }
    ]
  },
  "cocaine_meth:minimal": {
    "nidaDrug": "Illicit Stimulants",
    "nidaRiskLevel": "Minimal",
    "displayTitle": "Stimulant Risk Level:  Minimal Risk",
    "description": "Patients who report no past 12 months stimulant use are currently at minimal risk for adverse outcomes associated with stimulant use.\n\nNote: Those who report stimulant use in previous years but have not used in the past 12 months are at risk for relapse.",
    "suggestedActionIntro": "The suggested action for this risk level is to deliver a prevention message to continue abstinence. This is especially relevant for young adults and patients with medical conditions that may be worsened by stimulant use.",
    "suggestedActions": [
      "For those who have never used stimulants reinforce abstinence.",
      "For those who report stimulant use in the previous years, give positive reinforcement to maintain abstinence for overall health benefits.",
      "Personalize the prevention message as much as possible.",
      "For example: support recent abstinence for patients with depression, discuss the link between stimulant use and depressive symptoms."
    ],
    "additionalResources": []
  },
  "stimulant_rx:low": {
    "nidaDrug": "Prescription Stimulants",
    "nidaRiskLevel": "Low",
    "displayTitle": "Stimulant Risk Level: Undetermined Risk",
    "description": "Since the patient may have used stimulants during the past 12 months, they may still be at risk for adverse outcomes despite no use in the past 3 months and may meet DSM-5 criteria for Stimulant Use Disorder.\n\nNote: Patients who report no past 12 month stimulant use are currently at an undetermined risk for adverse outcomes associated with stimulant use. Those who report stimulant use in previous years but have not used in the past 12 months may be at risk for relapse or other complications.",
    "suggestedActionIntro": "The suggested action for a “no recent (i.e. no past 3 months) stimulant use” result is to deliver a prevention message to continue abstinence. This is especially relevant for young adults and patients with medical conditions that may be worsened by stimulant use. Ask additional questions to determine use frequency and patterns in the previous time periods in order to better determine risk level.",
    "suggestedActions": [
      "Give positive reinforcement for abstinence.",
      "Personalize the prevention message as much as possible.",
      "For example: support recent abstinence for patients with depression, discuss the link between substance use and depressive symptoms."
    ],
    "additionalResources": [
      {
        "label": "Prevention Resources – NIDA",
        "url": "https://www.drugabuse.gov/related-topics/prevention"
      },
      {
        "label": "A Comprehensive Approach to Drug Prevention – Office of National Drug Control Policy",
        "url": "https://obamawhitehouse.archives.gov/ondcp/prevention"
      }
    ]
  },
  "tobacco:low": {
    "nidaDrug": "Tobacco",
    "nidaRiskLevel": "Low",
    "displayTitle": "Tobacco Risk Level: In Early Remission, But at Risk",
    "description": "Since the patient reports tobacco use during the past 12 months, they may still be at risk for adverse outcomes despite no use in the past 3 months and may meet DSM-5 criteria for Tobacco Use Disorder.",
    "suggestedActionIntro": "The suggested action for a “no recent (i.e. no past 3 months) tobacco use” result is to give positive reinforcement to maintain abstinence. Ask additional questions to determine use frequency and patterns in the previous time periods in order to better determine risk level.",
    "suggestedActions": [
      "Since the patient reports tobacco use in the past 12 months, consider exploring the severity of tobacco use through a clinical interview either using questions from the Fagerstrom Test for Nicotine Dependence or DSM-5 Tobacco Use Disorder criteria.",
      "Personalize the prevention message as much as possible.",
      "For example: support recent abstinence, identify the impact of tobacco use on medical conditions, depression as a risk for relapse to tobacco use, etc.",
      "Offer a referral for counseling or a support group to maintain abstinence."
    ],
    "additionalResources": []
  },
  "tobacco:minimal": {
    "nidaDrug": "Tobacco",
    "nidaRiskLevel": "Minimal",
    "displayTitle": "Tobacco Risk Level: Minimal Risk",
    "description": "Patients who report no past 12 months tobacco use are currently at minimal risk for adverse outcomes associated with tobacco use.\n\nNote: Those who report tobacco use in previous years but have not used in the past 12 months are at risk for relapse.",
    "suggestedActionIntro": "The suggested action for this risk level is to deliver a prevention message to continue abstinence.",
    "suggestedActions": [
      "For those who have never used tobacco reinforce abstinence.",
      "For those who report tobacco use in the previous years, give positive reinforcement to maintain abstinence for overall health benefits.",
      "Personalize the prevention message as much as possible.",
      "For example: support recent abstinence, identify the impact of tobacco use on medical conditions, depression as a risk for relapse to tobacco use, etc."
    ],
    "additionalResources": []
  },
  "tobacco:high": {
    "nidaDrug": "Tobacco",
    "nidaRiskLevel": "High",
    "displayTitle": "Tobacco Risk Level: High Risk for Tobacco Use Disorder",
    "description": "Patients with this result are at high risk for adverse outcomes related to tobacco use and are highly likely to meet DSM-5 criteria for a Tobacco Use Disorder.",
    "suggestedActionIntro": "The suggested intervention for this risk level is to confirm diagnosis through a clinical interview either using questions from the Fagerstrom Test for Nicotine Dependence or DSM-5 Tobacco Use Disorder criteria.",
    "suggestedActions": [
      "Express concern and recommend cessation",
      "Use the FRAMES components and motivational interviewing techniques (see references for specific resources) to encourage engagement in treatment.",
      "Consider prescribing medications to treat moderate to severe tobacco dependence (nicotine replacement, bupropion SR, varenicline).",
      "Offer a referral to support groups or counseling for tobacco cessation.",
      "Arrange follow-up."
    ],
    "additionalResources": [
      {
        "label": "Helping Smokers Quit: A Guide for Clinicians – Agency for Healthcare Research and Quality",
        "url": "https://innovations.ahrq.gov/qualitytools/helping-smokers-quit-guide-clinicians"
      },
      {
        "label": "Screening, Brief Intervention & Referral to Treatment Training Manual – Yale School of Medicine",
        "url": "https://medicine.yale.edu/sbirt/implementation/tools/manuals/sbirt%20training%20manual_2012_100719_284_21902_v3.pdf"
      },
      {
        "label": "Motivational Interviewing Skills Practice – NIDA",
        "url": "https://nida.nih.gov/blending-initiative/cme-ce-simulation"
      },
      {
        "label": "OARS Essential Communication Techniques – Oregon.gov",
        "url": "https://public.health.oregon.gov/HealthyPeopleFamilies/ReproductiveSexualHealth/Documents/edmat/OARSEssentialCommunicationTechniques.pdf"
      }
    ]
  },
  "tobacco:moderate": {
    "nidaDrug": "Tobacco",
    "nidaRiskLevel": "Moderate",
    "displayTitle": "Tobacco Risk Level: Problem Use - Risk for Adverse Outcomes",
    "description": "Patients with this risk level are using tobacco in ways that can have important implications for their health, and may meet DSM-5 criteria for Tobacco Use Disorder at a lower level of severity. They are at risk for adverse outcomes associated with their tobacco use.",
    "suggestedActionIntro": "The suggested intervention for patients in the “problem use” group is to explore the severity of problem use through a clinical interview either using questions from the Fagerstrom Test for Nicotine Dependence or DSM-5 Tobacco Use Disorder criteria.",
    "suggestedActions": [
      "Express concern through a brief intervention and recommend cessation.",
      "Use the FRAMES components and motivational interviewing techniques (see references for specific resources) to encourage change.",
      "Provide on-site counseling or a referral for off-site counseling and/or support group to complement medication treatment.",
      "Arrange follow-up."
    ],
    "additionalResources": [
      {
        "label": "Helping Smokers Quit: A Guide for Clinicians – Agency for Healthcare Research and Quality",
        "url": "https://innovations.ahrq.gov/qualitytools/helping-smokers-quit-guide-clinicians"
      },
      {
        "label": "Screening, Brief Intervention & Referral to Treatment Training Manual – Yale School of Medicine",
        "url": "https://medicine.yale.edu/sbirt/implementation/tools/manuals/sbirt%20training%20manual_2012_100719_284_21902_v3.pdf"
      },
      {
        "label": "Motivational Interviewing Skills Practice – NIDA",
        "url": "https://nida.nih.gov/blending-initiative/cme-ce-simulation"
      },
      {
        "label": "OARS Essential Communication Techniques – Oregon.gov",
        "url": "https://public.health.oregon.gov/HealthyPeopleFamilies/ReproductiveSexualHealth/Documents/edmat/OARSEssentialCommunicationTechniques.pdf"
      }
    ]
  }
};

export function nidaTapsSummaryEntry(dimensionId, nidaLevel) {
  if (!dimensionId || !nidaLevel) return null;
  return NIDA_TAPS_SUMMARY_BY_KEY[`${dimensionId}:${nidaLevel}`] || null;
}
