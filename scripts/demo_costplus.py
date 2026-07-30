from backend.services.optimization.cost import lookup_costplus_price

for drug in ["Metformin", "Lisinopril", "Omeprazole"]:
    print("\n" + "=" * 60)
    print(drug)

    matches = lookup_costplus_price(drug)

    if not matches:
        print("NO MATCHES")
        continue

    for m in matches:
        print(
            m["display_name"],
            m["strength"],
            "$" + str(m["patient_price_with_shipping"])
        )
