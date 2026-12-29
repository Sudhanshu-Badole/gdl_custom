// GIDL login page wording. Changes text only; Frappe's login handlers stay as they are.
frappe.ready(() => {
	if (document.body.dataset.path !== "login") return;

	$(".for-login, .for-email-login, .for-login-with-email-link")
		.find(".page-card-head h4")
		.text(__("Sign in to your account"));
	$('.form-login button[type="submit"]').text(__("Sign In"));
	$(".login-content").append(
		$('<div class="gdl-login-footer"></div>').text("GreenDigital Limited • ERP Portal")
	);
});
