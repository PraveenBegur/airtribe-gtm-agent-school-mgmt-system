const dialog = document.querySelector("#enquiry-dialog");
const form = document.querySelector("#enquiry-form");
const requirements = form.elements.namedItem("requirements");
const count = document.querySelector("#requirements-count");
const error = document.querySelector("#form-error");
const receipt = document.querySelector("#receipt");
const submit = form.querySelector('button[type="submit"]');
const limit = 50;

function updateCount() {
  const length = Array.from(requirements.value).length;
  count.textContent = `${length} / ${limit} characters`;
  requirements.setCustomValidity(length > limit ? "Enter 50 characters or fewer." : "");
}

document.querySelector("#open-enquiry").addEventListener("click", () => {
  receipt.textContent = "";
  dialog.showModal();
});
document.querySelector("#close-enquiry").addEventListener("click", () => dialog.close());
requirements.addEventListener("input", updateCount);

form.addEventListener("submit", async (event) => {
  event.preventDefault();
  if (submit.disabled) return;
  submit.disabled = true;
  error.textContent = "";
  try {
    const response = await fetch("/enquiries", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(Object.fromEntries(new FormData(form))),
    });
    if (response.status === 422) {
      error.textContent = "Check that each field is filled in and your email and phone number are valid.";
      return;
    }
    if (!response.ok) throw new Error("Enquiry submission failed");
    form.reset();
    updateCount();
    dialog.close();
    receipt.textContent = "Thank you. We received your enquiry.";
  } catch {
    error.textContent = "Your enquiry could not be sent. Please try again.";
  } finally {
    submit.disabled = false;
  }
});
