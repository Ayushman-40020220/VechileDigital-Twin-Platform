param(
    [string]$Region = "us-east-1",
    [string]$ProjectName = "vehicle-twin"
)

$ErrorActionPreference = "Stop"

if (-not (Get-Command aws -ErrorAction SilentlyContinue)) {
    throw "AWS CLI is required. Install it and run aws configure (or use an AWS profile) first."
}
if (-not (Get-Command docker -ErrorAction SilentlyContinue)) {
    throw "Docker Desktop is required to build and publish the service images."
}

$accountId = aws sts get-caller-identity --query Account --output text --region $Region
if ($LASTEXITCODE -ne 0) { throw "AWS sign-in failed. Check your AWS CLI profile and region." }
$registry = "$accountId.dkr.ecr.$Region.amazonaws.com"

foreach ($component in @("backend", "frontend", "simulator")) {
    $repository = "$ProjectName-$component"
    aws ecr describe-repositories --repository-names $repository --region $Region *> $null
    if ($LASTEXITCODE -ne 0) {
        aws ecr create-repository --repository-name $repository --region $Region *> $null
        if ($LASTEXITCODE -ne 0) { throw "Could not create ECR repository $repository." }
    }
}

aws ecr get-login-password --region $Region | docker login --username AWS --password-stdin $registry
if ($LASTEXITCODE -ne 0) { throw "Could not sign Docker in to Amazon ECR." }

$images = @(
    @{ Name = "backend"; Context = "backend" },
    @{ Name = "frontend"; Context = "frontend" },
    @{ Name = "simulator"; Context = "simulator" }
)
foreach ($image in $images) {
    $tag = "$registry/$ProjectName-$($image.Name):latest"
    docker build --tag $tag $image.Context
    if ($LASTEXITCODE -ne 0) { throw "Docker build failed for $($image.Name)." }
    docker push $tag
    if ($LASTEXITCODE -ne 0) { throw "Image publish failed for $($image.Name)." }
}

aws cloudformation deploy `
    --template-file aws/template.yaml `
    --stack-name $ProjectName `
    --capabilities CAPABILITY_IAM `
    --parameter-overrides "ProjectName=$ProjectName" "ImageTag=latest" `
    --region $Region
if ($LASTEXITCODE -ne 0) { throw "CloudFormation deployment failed. Review the stack events in AWS." }

aws ecs update-service --cluster $ProjectName --service $ProjectName --force-new-deployment --region $Region *> $null
if ($LASTEXITCODE -ne 0) { throw "Could not restart the ECS service after deployment." }

$url = aws cloudformation describe-stacks --stack-name $ProjectName --region $Region --query "Stacks[0].Outputs[?OutputKey=='DashboardUrl'].OutputValue | [0]" --output text
Write-Host "Vehicle Twin is deploying at: $url"
