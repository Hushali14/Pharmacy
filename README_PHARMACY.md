# Pharmacy module — how it works and how to run it

## The flow
1. Parent registers the child in the patient app (already existed).
2. **Doctor** examines the child → Doctor Panel → **Prescriptions** → picks the patient, searches medicines (shows what the pharmacy has in stock), sets dose / how often / days / bottles → **Send to patient & pharmacy**.
3. The **patient app** gets a notification straight away (bell badge + banner, and a card under *Prescriptions*). It says which medicines, and to tell the pharmacy the child's name.
4. At the counter the patient says the name. The pharmacist types it in **Pharmacy Counter** → the waiting prescription appears (it also shows up in the *Waiting* list by itself).
5. The pharmacist ticks **"Patient has shown the prescription"**, checks the lines, presses **Dispense & update stock**. Stock goes down automatically, a receipt is made, and the patient is told what was collected.

## Start it
- Double-click **`Start_Pharmacy.bat`** (first run installs requirements). Keep the black window open.
- Pharmacy screen: `http://127.0.0.1:8000/pharmacy.html`. Doctor Panel: `/admin.html`. The window prints a Wi-Fi address too, so a second laptop on the same Wi-Fi can open the pharmacy screen from the laptop that runs the server.
- Login: username `pharmacy`, password from `backend/.env` (`PHARMACY_PASSWORD`).
  **Copy `.env.example` to `.env` and change the password before real use.** The built-in fallback is `pharmacy123`.
- If you use the online setup (Render + Supabase) nothing to start: open `https://<your-site>/pharmacy.html`.

## First-time setup (10 minutes)
1. Sign in → **Medicines & stock** → **Receive stock**. For each medicine you physically have: batch number, expiry month/year, quantity, MRP. Use *Add & enter next* to enter a whole delivery quickly.
2. The catalogue already holds 186 medicines from your supplier files (see `medicine_database.xlsx`). Ajanta/Anvaxx, generics and clinic items have no price yet — enter the MRP on the pack when you receive them.
3. New supplier price list later? **Import price list** (save as CSV). It adds/updates medicines and never changes stock.

## Rules the system enforces
- Stock is tracked per **batch with expiry**. The batch that expires first is used first. **Expired batches are never sold.**
- Stock can't go below zero, and two counters can't sell the same last bottle (tested).
- Every change (received, sold, removed, corrected) is written to **History → Stock record** with who did it.
- **Substitution:** if the prescribed brand is out, only medicines with the *same composition and form* are offered. The doctor can tick **"Do not substitute"** and then no substitute is allowed. Substitutes are marked on the receipt.
- Medicines the doctor types in by hand must be matched to a catalogue medicine at the counter.
- Injections, anaesthetics, mydriatics, OVDs, airway items are **clinic use only**: tracked, but cannot be prescribed or sold.
- A prescription is valid for the days the doctor chose (default 30). Expired / cancelled prescriptions can't be dispensed.
- The pharmacy screen shows the pharmacy only what it needs: child's name, age, guardian, last 4 digits of the phone, and the prescription — no clinical records.

## Backup
- `Backup_Data.bat` copies the local database into `backups\`. Do this daily and copy to a pen drive / cloud drive. (With Supabase, your provider holds the data.)

## Honest limits
- Patient alerts appear when the patient app/website is open (checked every ~20 s), and as a phone/desktop notification if allowed and the app is open in the background. True push when the app is fully closed needs a push-notification service (not included).
- Selling without a prescription (walk-in counter sales) is not in this version.
- Prices are per bottle/tube/strip as listed by the supplier; there is no GST/invoice numbering — receipts are simple.
