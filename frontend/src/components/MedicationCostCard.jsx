import { formatMonthlyCost } from "../lib/patientAskCards";

function priceAmountLabel(price) {
  const amount = formatMonthlyCost(price.estimated_monthly_cost);
  if (price.has_price && amount) return `${amount}/month`;
  return "Not available";
}

function priceHeading(price) {
  if (price.prescription_kind === "brand" && price.generic_available) {
    return "Estimated cash price";
  }
  return "Estimated Cost Plus cash price";
}

export default function MedicationCostCard({ price }) {
  const kindLabel = price.prescription_kind === "brand" ? "Brand" : "Generic";
  const showEquivalentGeneric = price.prescription_kind === "brand"
    && price.generic_available
    && price.equivalent_generic_product;
  const showGenericUnavailable = price.prescription_kind === "brand"
    && price.generic_available === false
    && !price.has_price;

  return (
    <li className="patient-cost-row patient-cost-row--structured">
      <div className="patient-cost-block">
        <p className="patient-cost-kicker">{`Current medication (${kindLabel})`}</p>
        <p className="patient-cost-med">{price.medication}</p>
      </div>

      {showEquivalentGeneric ? (
        <div className="patient-cost-block">
          <p className="patient-cost-kicker">Equivalent generic priced by Cost Plus Drugs</p>
          <p className="patient-cost-med">{price.equivalent_generic_product}</p>
        </div>
      ) : null}

      {showGenericUnavailable ? (
        <div className="patient-cost-block">
          <p className="patient-cost-kicker">Generic available</p>
          <p className="patient-cost-med">No</p>
        </div>
      ) : null}

      <div className="patient-cost-block patient-cost-block--price">
        <p className="patient-cost-kicker">{priceHeading(price)}</p>
        <p className={`patient-cost-amount${price.has_price ? "" : " patient-cost-amount--unavailable"}`}>
          {priceAmountLabel(price)}
        </p>
        {price.quantity_label ? (
          <>
            <p className="patient-cost-kicker patient-cost-kicker--quantity">Quantity priced</p>
            <p className="patient-cost-quantity">{price.quantity_label}</p>
          </>
        ) : price.days_supply_label ? (
          <>
            <p className="patient-cost-kicker patient-cost-kicker--quantity">Days supply priced</p>
            <p className="patient-cost-quantity">{price.days_supply_label}</p>
          </>
        ) : null}
      </div>
    </li>
  );
}
