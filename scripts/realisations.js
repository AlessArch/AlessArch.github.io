// --- Filtres chantiers ---
const filtres = document.querySelectorAll('.filtre');
const chantiers = document.querySelectorAll('.chantier');

filtres.forEach(btn => {
    // Un filtre sans aucun chantier afficherait une page vide : on le masque.
    // Il réapparaît tout seul dès qu'une carte de cette catégorie est ajoutée.
    const cat = btn.dataset.filtre;
    if (cat !== 'tous' && !document.querySelector(`.chantier[data-categorie="${cat}"]`)) {
        btn.hidden = true;
        return;
    }

    btn.addEventListener('click', () => {
        // Mettre à jour le bouton actif
        filtres.forEach(f => f.classList.remove('filtre--actif'));
        btn.classList.add('filtre--actif');

        const categorie = btn.dataset.filtre;

        chantiers.forEach(chantier => {
            if (categorie === 'tous' || chantier.dataset.categorie === categorie) {
                chantier.style.display = '';
            } else {
                chantier.style.display = 'none';
            }
        });
    });
});
