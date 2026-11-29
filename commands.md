. .venv/bin/activate
. ./.env  # sets TYPESAFE_API_KEY, see .env (not committed)
S="submodel-templates/published"
aaslint preprocess "$S/Sizing of Power Drive Trains/1/0/IDTA 02021-1-0_Template_Sizing of Power Drive Trains.json" --name sizing
aaslint preprocess "$S/Sizing of Power Drive Trains/1/0/IDTA 02021-1-0_Template_Sizing of Power Drive Trains.json" --name sizing
ls representations/sizing
aaslint run sizing --units collection --path TransformationMechanism --dry-run
aaslint run sizing --units collection --path TransformationMechanism --show-answers
nvim runs/sizing-base/
